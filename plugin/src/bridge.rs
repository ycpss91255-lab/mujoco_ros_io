use std::{
    collections::HashMap,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc, Mutex, Once,
    },
    thread::{self, JoinHandle},
    time::{Duration, Instant},
};

use futures::{FutureExt, StreamExt};
use pyo3::{exceptions::PyRuntimeError, prelude::*};
use r2r::{
    geometry_msgs::msg::Twist, rosgraph_msgs::msg::Clock, sensor_msgs::msg::JointState,
    std_msgs::msg::Header, Context, Node, Publisher, QosProfile,
};

use crate::{
    conversion::{control, stamp},
    sensors::Sensor,
};

type Targets = HashMap<String, Vec<(usize, u8)>>;
type Controls = (Vec<(usize, f64)>, Option<(f64, f64)>);

pub(crate) fn ros_error(error: r2r::Error) -> PyErr {
    PyRuntimeError::new_err(error.to_string())
}

fn closed() -> PyErr {
    PyRuntimeError::new_err("ROS bridge is closed")
}

fn wheel_controls(
    twist: &mut Option<(f64, f64, f64)>,
    previous: &mut Option<f64>,
    incoming: Option<(f64, f64)>,
    now: f64,
    half_track: f64,
) -> (f64, f64) {
    if previous.replace(now).is_some_and(|time| now < time) {
        *twist = None;
    } else if let Some((linear, angular)) = incoming {
        *twist = Some((now, linear, angular));
    }
    match *twist {
        Some((received, linear, angular)) if now - received < 0.5 => (
            (linear - half_track * angular) / 0.08,
            (linear + half_track * angular) / 0.08,
        ),
        _ => {
            *twist = None;
            (0.0, 0.0)
        }
    }
}

fn joint_controls(
    targets: &Targets,
    command: &JointState,
    mut warn: impl FnMut(String),
) -> Vec<(usize, f64)> {
    let mut controls = Vec::new();
    for (index, name) in command.name.iter().enumerate() {
        let Some(actuators) = targets.get(name) else {
            warn(format!(
                "ignoring command to joint {name}: no supported joint transmission"
            ));
            continue;
        };
        for &(actuator, mode) in actuators {
            if mode == 0 {
                warn(format!(
                    "ignoring command to joint {name}: unsupported actuator {actuator}"
                ));
            } else if let Some(value) = control(mode, command, index) {
                controls.push((actuator, value));
            } else {
                warn(format!("ignoring command to joint {name}: missing or non-finite value for actuator {actuator}"));
            }
        }
    }
    controls
}

#[derive(Default)]
struct Pending {
    joints: HashMap<usize, f64>,
    twist: Option<(f64, f64)>,
}

impl Pending {
    fn queue_joints(&mut self, command: &JointState, targets: &Targets, warn: impl FnMut(String)) {
        self.joints.extend(joint_controls(targets, command, warn));
    }

    fn take_joints(&mut self) -> Vec<(usize, f64)> {
        self.joints.drain().collect()
    }
}

struct Publishers {
    clock: Option<Publisher<Clock>>,
    joints: Publisher<JointState>,
    sensors: HashMap<(String, String), Sensor>,
}

#[pyclass]
pub struct Bridge {
    node: Option<Arc<Mutex<Node>>>,
    publishers: Option<Mutex<Publishers>>,
    pending: Arc<Mutex<Pending>>,
    stop: Arc<AtomicBool>,
    worker: Option<JoinHandle<()>>,
    chassis: bool,
    twist: Option<(f64, f64, f64)>,
    last_time: Option<f64>,
}

impl Bridge {
    fn stop_worker(&mut self) -> thread::Result<()> {
        self.stop.store(true, Ordering::Release);
        if let Some(worker) = self.worker.take() {
            let result = worker.join();
            self.publishers.take();
            self.node.take();
            return result;
        }
        Ok(())
    }
}

impl Drop for Bridge {
    fn drop(&mut self) {
        if self.stop_worker().is_err() {
            r2r::log_error!("mujoco_ros_io", "ROS worker panicked");
        }
    }
}

#[pymethods]
impl Bridge {
    #[new]
    #[pyo3(signature = (chassis, targets, states_topic, command_topic, queue_size, clock_topic, command_depth, namespace, node_name, velocity_topic))]
    fn new(
        chassis: bool,
        targets: Targets,
        states_topic: &str,
        command_topic: &str,
        queue_size: usize,
        clock_topic: Option<&str>,
        command_depth: usize,
        namespace: &str,
        node_name: &str,
        velocity_topic: &str,
    ) -> PyResult<Self> {
        let context = Context::create().map_err(ros_error)?;
        static LOG_DISCOVERY: Once = Once::new();
        LOG_DISCOVERY.call_once(|| {
            let requested = std::env::var("ROS_AUTOMATIC_DISCOVERY_RANGE").unwrap_or_default();
            let discovery = if std::env::var("ROS_LOCALHOST_ONLY").as_deref() == Ok("1") {
                "LOCALHOST"
            } else {
                match requested.as_str() {
                    "" => "SUBNET",
                    "OFF" | "LOCALHOST" | "SUBNET" | "SYSTEM_DEFAULT" => &requested,
                    _ => "LOCALHOST",
                }
            };
            let domain = std::env::var("ROS_DOMAIN_ID").unwrap_or_default();
            let domain = if domain.is_empty() { "0" } else { &domain };
            println!(
                "[mujoco_ros_io] ROS_AUTOMATIC_DISCOVERY_RANGE={discovery} ROS_DOMAIN_ID={domain}"
            );
        });
        let mut node = Node::create(context.clone(), node_name, namespace).map_err(ros_error)?;
        let qos = QosProfile::default().keep_last(queue_size);
        let clock = clock_topic
            .map(|topic| node.create_publisher(topic, qos.clone()))
            .transpose()
            .map_err(ros_error)?;
        let joints = node
            .create_publisher(states_topic, qos.clone())
            .map_err(ros_error)?;
        let mut joint_command = if targets.is_empty() {
            None
        } else {
            Some(
                node.subscribe::<JointState>(command_topic, qos.clone().keep_last(command_depth))
                    .map_err(ros_error)?,
            )
        };
        let mut cmd_vel = if chassis {
            Some(
                node.subscribe::<Twist>(velocity_topic, qos.keep_last(1))
                    .map_err(ros_error)?,
            )
        } else {
            None
        };
        let node = Arc::new(Mutex::new(node));
        let pending = Arc::new(Mutex::new(Pending::default()));
        let stop = Arc::new(AtomicBool::new(false));
        let worker_node = node.clone();
        let worker_pending = pending.clone();
        let worker_stop = stop.clone();
        let worker = thread::Builder::new()
            .name("mujoco_ros_io".into())
            .spawn(move || {
                let mut next_joint_warning = Instant::now();
                let mut next_twist_warning = Instant::now();
                while !worker_stop.load(Ordering::Acquire) && context.is_valid() {
                    worker_node.lock().unwrap().spin_once(Duration::ZERO);
                    let mut incoming = worker_pending.lock().unwrap();
                    if let Some(stream) = &mut joint_command {
                        while let Some(Some(message)) = stream.next().now_or_never() {
                            incoming.queue_joints(&message, &targets, |message| {
                                let now = Instant::now();
                                if now >= next_joint_warning {
                                    r2r::log_warn!("mujoco_ros_io", "{message}");
                                    next_joint_warning = now + Duration::from_secs(1);
                                }
                            });
                        }
                    }
                    if let Some(stream) = &mut cmd_vel {
                        while let Some(Some(message)) = stream.next().now_or_never() {
                            if message.linear.x.is_finite() && message.angular.z.is_finite() {
                                incoming.twist = Some((message.linear.x, message.angular.z));
                            } else if Instant::now() >= next_twist_warning {
                                r2r::log_warn!("mujoco_ros_io", "ignoring non-finite /cmd_vel");
                                next_twist_warning = Instant::now() + Duration::from_secs(1);
                            }
                        }
                    }
                    drop(incoming);
                    thread::sleep(Duration::from_millis(2));
                }
            })?;
        Ok(Self {
            node: Some(node),
            publishers: Some(Mutex::new(Publishers {
                clock,
                joints,
                sensors: HashMap::new(),
            })),
            pending,
            stop,
            worker: Some(worker),
            chassis,
            twist: None,
            last_time: None,
        })
    }

    fn commands(&mut self, now: f64, half_track: f64) -> Controls {
        let (controls, incoming_twist) = {
            let mut pending = self.pending.lock().unwrap();
            (pending.take_joints(), pending.twist.take())
        };
        let wheels = self.chassis.then(|| {
            wheel_controls(
                &mut self.twist,
                &mut self.last_time,
                incoming_twist,
                now,
                half_track,
            )
        });
        (controls, wheels)
    }

    fn publish_state(
        &mut self,
        py: Python<'_>,
        now: f64,
        name: Vec<String>,
        position: Vec<f64>,
        velocity: Vec<f64>,
        effort: Vec<f64>,
    ) -> PyResult<()> {
        let clock = stamp(now);
        let joints = JointState {
            header: Header {
                stamp: clock.clone(),
                frame_id: String::new(),
            },
            name,
            position,
            velocity,
            effort,
        };
        let publishers = self
            .publishers
            .as_mut()
            .ok_or_else(closed)?
            .get_mut()
            .unwrap();
        py.allow_threads(move || {
            if let Some(publisher) = &publishers.clock {
                publisher.publish(&Clock { clock }).map_err(ros_error)?;
            }
            publishers.joints.publish(&joints).map_err(ros_error)
        })
    }

    #[pyo3(signature = (name, kind, topic, frame, vertical_fov=None, info_topic=None))]
    fn add_sensor(
        &mut self,
        name: String,
        kind: String,
        topic: &str,
        frame: String,
        vertical_fov: Option<f64>,
        info_topic: Option<&str>,
    ) -> PyResult<()> {
        let key = (name, kind);
        let sensors = &mut self
            .publishers
            .as_mut()
            .ok_or_else(closed)?
            .get_mut()
            .unwrap()
            .sensors;
        if sensors.contains_key(&key) {
            return Err(PyRuntimeError::new_err(format!(
                "duplicate OutputHub source {key:?}"
            )));
        }
        let sensor = Sensor::new(
            &mut self.node.as_ref().ok_or_else(closed)?.lock().unwrap(),
            &key.1,
            topic,
            frame,
            vertical_fov,
            info_topic,
        )?;
        sensors.insert(key, sensor);
        Ok(())
    }

    #[pyo3(signature = (name, kind, now, data, pose=None))]
    fn publish_frame(
        &mut self,
        name: String,
        kind: String,
        now: f64,
        data: &Bound<'_, PyAny>,
        pose: Option<([f64; 3], [f64; 9])>,
    ) -> PyResult<()> {
        self.publishers
            .as_mut()
            .ok_or_else(closed)?
            .get_mut()
            .unwrap()
            .sensors
            .get(&(name, kind))
            .ok_or_else(|| PyRuntimeError::new_err("unregistered OutputHub source"))?
            .publish(now, data, pose)
    }

    fn close(&mut self, py: Python<'_>) -> PyResult<()> {
        py.allow_threads(|| self.stop_worker())
            .map_err(|_| PyRuntimeError::new_err("ROS worker panicked"))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn partial_joint_commands_accumulate_until_taken() {
        let targets = Targets::from([("a".into(), vec![(0, 1)]), ("b".into(), vec![(1, 2)])]);
        let mut pending = Pending::default();
        pending.queue_joints(
            &JointState {
                name: vec!["a".into()],
                position: vec![0.1],
                ..Default::default()
            },
            &targets,
            |message| panic!("{message}"),
        );
        pending.queue_joints(
            &JointState {
                name: vec!["b".into()],
                velocity: vec![0.2],
                ..Default::default()
            },
            &targets,
            |message| panic!("{message}"),
        );
        pending.queue_joints(
            &JointState {
                name: vec!["a".into()],
                position: vec![0.4],
                ..Default::default()
            },
            &targets,
            |message| panic!("{message}"),
        );
        let mut controls = pending.take_joints();
        controls.sort_unstable_by_key(|&(actuator, _)| actuator);
        assert_eq!(controls, vec![(0, 0.4), (1, 0.2)]);
        assert!(pending.take_joints().is_empty());
    }

    #[test]
    fn wheels_stop_on_startup_timeout_and_rewind() {
        let (mut twist, mut previous) = (None, None);
        let mut step =
            |now, incoming| wheel_controls(&mut twist, &mut previous, incoming, now, 0.2);
        assert_eq!(step(0.0, None), (0.0, 0.0));
        let (left, right) = step(1.0, Some((0.32, 0.8)));
        assert!((left - 2.0).abs() < 1e-12 && (right - 6.0).abs() < 1e-12);
        assert_eq!(step(1.49, None), (left, right));
        assert_eq!(step(1.5, None), (0.0, 0.0));
        assert_eq!(step(2.0, None), (0.0, 0.0));
        assert_eq!(step(3.0, Some((0.32, 0.0))), (4.0, 4.0));
        assert_eq!(step(0.0, Some((0.32, 0.0))), (0.0, 0.0));
        assert_eq!(step(0.1, None), (0.0, 0.0));
    }

    #[test]
    fn joint_subset_warns_for_unknown_unsupported_and_missing_values() {
        let targets = Targets::from([
            ("unused".into(), vec![(0, 1)]),
            ("velocity".into(), vec![(1, 2), (2, 0)]),
            ("position".into(), vec![(3, 1)]),
            ("effort".into(), vec![(4, 3)]),
        ]);
        let command = JointState {
            name: ["velocity", "unknown", "position", "effort"]
                .map(String::from)
                .to_vec(),
            velocity: vec![2.0],
            position: vec![0.0, 0.0],
            ..Default::default()
        };
        let mut warnings = Vec::new();
        assert_eq!(
            joint_controls(&targets, &command, |warning| warnings.push(warning)),
            vec![(1, 2.0)]
        );
        assert_eq!(warnings.len(), 4);
        for (warning, joint) in warnings
            .iter()
            .zip(["velocity", "unknown", "position", "effort"])
        {
            assert!(warning.contains(joint));
        }
    }
}
