use pyo3::{
    buffer::PyBuffer,
    exceptions::{PyMemoryError, PyValueError},
    prelude::*,
};
use r2r::{
    geometry_msgs::msg::{Quaternion, Vector3},
    sensor_msgs::msg::{CameraInfo, Image, Imu, LaserScan, PointCloud2, PointField},
    std_msgs::msg::Header,
    NativeMsg, Node, Publisher, QosProfile, WrappedTypesupport,
};

use r2r_rcl::{
    rosidl_runtime_c__float32__Sequence__fini, rosidl_runtime_c__float32__Sequence__init,
    rosidl_runtime_c__uint8__Sequence, rosidl_runtime_c__uint8__Sequence__fini,
    rosidl_runtime_c__uint8__Sequence__init,
};

use crate::{bridge::ros_error, conversion::stamp};

type Pose = ([f64; 3], [f64; 9]);

enum Output {
    Image {
        image: Publisher<Image>,
        info: Publisher<CameraInfo>,
        depth: bool,
        vertical_fov: Option<f64>,
    },
    Scan(Publisher<LaserScan>),
    Points(Publisher<PointCloud2>),
    Imu(Publisher<Imu>),
}

pub struct Sensor {
    frame: String,
    output: Output,
}

fn message_bytes(
    sequence: &mut rosidl_runtime_c__uint8__Sequence,
    length: usize,
) -> PyResult<&mut [u8]> {
    unsafe {
        rosidl_runtime_c__uint8__Sequence__fini(sequence);
        if !rosidl_runtime_c__uint8__Sequence__init(sequence, length) {
            return Err(PyMemoryError::new_err(
                "ROS byte sequence allocation failed",
            ));
        }
        if length == 0 {
            return Ok(&mut []);
        }
        Ok(std::slice::from_raw_parts_mut(sequence.data, sequence.size))
    }
}

fn sensor_qos() -> QosProfile {
    QosProfile::default().reliable().keep_last(10).volatile()
}

impl Sensor {
    pub fn new(
        node: &mut Node,
        kind: &str,
        topic: &str,
        frame: String,
        vertical_fov: Option<f64>,
    ) -> PyResult<Self> {
        let qos = sensor_qos();
        let output = match kind {
            "rgb" | "depth" => {
                let prefix = topic
                    .strip_suffix("/image_raw")
                    .ok_or_else(|| PyValueError::new_err("image topic must end in /image_raw"))?;
                Output::Image {
                    image: node
                        .create_publisher(topic, qos.clone())
                        .map_err(ros_error)?,
                    info: node
                        .create_publisher(&format!("{prefix}/camera_info"), qos)
                        .map_err(ros_error)?,
                    depth: kind == "depth",
                    vertical_fov,
                }
            }
            "lidar_2d" => Output::Scan(node.create_publisher(topic, qos).map_err(ros_error)?),
            "lidar_3d" => Output::Points(node.create_publisher(topic, qos).map_err(ros_error)?),
            "imu" => Output::Imu(node.create_publisher(topic, qos).map_err(ros_error)?),
            _ => {
                return Err(PyValueError::new_err(format!(
                    "unsupported OutputHub kind {kind}"
                )))
            }
        };
        Ok(Self { frame, output })
    }

    pub fn publish(&self, now: f64, data: &Bound<'_, PyAny>, pose: Option<Pose>) -> PyResult<()> {
        let header = Header {
            stamp: stamp(now),
            frame_id: self.frame.clone(),
        };
        match &self.output {
            Output::Image {
                image,
                info,
                depth,
                vertical_fov,
            } => {
                let (mut message, calibration) =
                    image_message(header, data, *depth, *vertical_fov)?;
                image.publish_native(&mut message).map_err(ros_error)?;
                info.publish(&calibration).map_err(ros_error)
            }
            Output::Scan(publisher) => {
                let mut message = scan_message(header, data, pose)?;
                publisher.publish_native(&mut message).map_err(ros_error)
            }

            Output::Points(publisher) => {
                let mut message = points_message(header, data, pose)?;
                publisher.publish_native(&mut message).map_err(ros_error)
            }
            Output::Imu(publisher) => publisher
                .publish(&imu_message(header, data)?)
                .map_err(ros_error),
        }
    }
}

fn image_message(
    header: Header,
    data: &Bound<'_, PyAny>,
    depth: bool,
    vertical_fov: Option<f64>,
) -> PyResult<(NativeMsg<Image>, CameraInfo)> {
    let mut message = NativeMsg::<Image>::new();
    header.copy_to_native(&mut message.header);
    let (height, width) = if depth {
        let buffer = PyBuffer::<f32>::get(data)?;
        let &[height, width] = buffer.shape() else {
            return Err(PyValueError::new_err("depth frame must have shape (H, W)"));
        };
        let pixels = buffer
            .as_slice(data.py())
            .ok_or_else(|| PyValueError::new_err("depth frame must be contiguous"))?;
        let bytes = message_bytes(&mut message.data, buffer.len_bytes())?;
        for (dest, pixel) in bytes.chunks_exact_mut(4).zip(pixels) {
            dest.copy_from_slice(&pixel.get().to_ne_bytes());
        }
        message.encoding.assign("32FC1");
        message.is_bigendian = cfg!(target_endian = "big") as u8;
        message.step = (width * 4) as u32;
        (height, width)
    } else {
        let buffer = PyBuffer::<u8>::get(data)?;
        let &[height, width, 3] = buffer.shape() else {
            return Err(PyValueError::new_err("RGB frame must have shape (H, W, 3)"));
        };
        let pixels = buffer
            .as_slice(data.py())
            .ok_or_else(|| PyValueError::new_err("RGB frame must be contiguous"))?;
        let bytes = message_bytes(&mut message.data, buffer.len_bytes())?;
        for (dest, pixel) in bytes.iter_mut().zip(pixels) {
            *dest = pixel.get();
        }
        message.encoding.assign("rgb8");
        message.step = (width * 3) as u32;
        (height, width)
    };
    message.height = height as u32;
    message.width = width as u32;
    let mut calibration = CameraInfo {
        header,
        height: message.height,
        width: message.width,
        ..Default::default()
    };
    if let Some(fov) = vertical_fov {
        let focal = height as f64 / (2.0 * (fov.to_radians() / 2.0).tan());
        let cx = width as f64 / 2.0;
        let cy = height as f64 / 2.0;
        calibration.distortion_model = "plumb_bob".into();
        calibration.d = vec![0.0; 5];
        calibration.k = vec![focal, 0.0, cx, 0.0, focal, cy, 0.0, 0.0, 1.0];
        calibration.r = vec![1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0];
        calibration.p = vec![focal, 0.0, cx, 0.0, 0.0, focal, cy, 0.0, 0.0, 0.0, 1.0, 0.0];
    }
    Ok((message, calibration))
}
fn scan_message(
    header: Header,
    data: &Bound<'_, PyAny>,
    pose: Option<Pose>,
) -> PyResult<NativeMsg<LaserScan>> {
    let angles = PyBuffer::<f32>::get(&data.get_item("angles")?)?;
    let ranges = PyBuffer::<f32>::get(&data.get_item("ranges")?)?;
    let py = data.py();
    let angles = angles
        .as_slice(py)
        .ok_or_else(|| PyValueError::new_err("scan angles must be contiguous"))?;
    let ranges = ranges
        .as_slice(py)
        .ok_or_else(|| PyValueError::new_err("scan ranges must be contiguous"))?;
    if angles.is_empty() || angles.len() != ranges.len() {
        return Err(PyValueError::new_err("scan requires one angle per range"));
    }
    let yaw = pose.map_or(0.0, |(_, rotation)| rotation[3].atan2(rotation[0])) as f32;
    let pi = std::f32::consts::PI;
    let circle = std::f32::consts::TAU;
    let mut samples: Vec<_> = angles
        .iter()
        .enumerate()
        .map(|(index, angle)| {
            let bearing = (angle.get() - yaw + pi).rem_euclid(circle) - pi;
            (bearing, index)
        })
        .collect();
    if samples.iter().any(|(angle, _)| !angle.is_finite()) {
        return Err(PyValueError::new_err("scan angles must be finite"));
    }
    samples.sort_unstable_by(|a, b| a.0.total_cmp(&b.0));
    let mut largest_gap = samples[0].0 + circle - samples[samples.len() - 1].0;
    let mut first = 0;
    for (index, pair) in samples.windows(2).enumerate() {
        let gap = pair[1].0 - pair[0].0;
        if gap > largest_gap + 1e-5 {
            first = index + 1;
            largest_gap = gap;
        }
    }
    for sample in &mut samples[..first] {
        sample.0 += circle;
    }
    samples.rotate_left(first);
    let angle_min = samples[0].0;
    let angle_max = samples[samples.len() - 1].0;
    let angle_increment = if samples.len() > 1 {
        (angle_max - angle_min) / (samples.len() - 1) as f32
    } else {
        0.0
    };
    let mut message = NativeMsg::<LaserScan>::new();
    header.copy_to_native(&mut message.header);
    message.angle_min = angle_min;
    message.angle_max = angle_max;
    message.angle_increment = angle_increment;
    message.range_max = f32::MAX;
    let bins = unsafe {
        rosidl_runtime_c__float32__Sequence__fini(&mut message.ranges);
        if !rosidl_runtime_c__float32__Sequence__init(&mut message.ranges, samples.len()) {
            return Err(PyMemoryError::new_err("ROS scan allocation failed"));
        }
        std::slice::from_raw_parts_mut(message.ranges.data, message.ranges.size)
    };
    bins.fill(f32::INFINITY);
    let last = bins.len() - 1;
    for (angle, source) in samples {
        let range = ranges[source].get();
        if range.is_finite() && range >= 0.0 {
            let index = if angle_increment > 0.0 {
                ((angle - angle_min) / angle_increment).round() as usize
            } else {
                0
            };
            let bin = &mut bins[index.min(last)];
            *bin = bin.min(range);
        }
    }
    Ok(message)
}

fn points_message(
    header: Header,
    data: &Bound<'_, PyAny>,
    pose: Option<Pose>,
) -> PyResult<NativeMsg<PointCloud2>> {
    let buffer = PyBuffer::<f32>::get(data)?;
    let &[width, 3] = buffer.shape() else {
        return Err(PyValueError::new_err("point cloud must have shape (N, 3)"));
    };
    let fields = ["x", "y", "z"]
        .into_iter()
        .enumerate()
        .map(|(index, name)| PointField {
            name: name.into(),
            offset: (index * 4) as u32,
            datatype: 7,
            count: 1,
        })
        .collect();
    let mut message = NativeMsg::<PointCloud2>::from(&PointCloud2 {
        header,
        height: 1,
        width: width as u32,
        fields,
        point_step: 12,
        row_step: (width * 12) as u32,
        is_dense: false,
        is_bigendian: cfg!(target_endian = "big"),
        ..Default::default()
    });
    let points = buffer
        .as_slice(data.py())
        .ok_or_else(|| PyValueError::new_err("point cloud must be contiguous"))?;
    let bytes = message_bytes(&mut message.data, buffer.len_bytes())?;
    for (dest, point) in bytes.chunks_exact_mut(12).zip(points.chunks_exact(3)) {
        let point: [f32; 3] = std::array::from_fn(|axis| point[axis].get());
        let local = if let Some((origin, rotation)) = pose {
            let world: [f64; 3] = std::array::from_fn(|axis| point[axis] as f64 - origin[axis]);
            std::array::from_fn(|axis| {
                (0..3)
                    .map(|j| world[j] * rotation[j * 3 + axis])
                    .sum::<f64>() as f32
            })
        } else {
            point
        };
        for (coord, value) in dest.chunks_exact_mut(4).zip(local) {
            coord.copy_from_slice(&value.to_ne_bytes());
        }
    }
    Ok(message)
}

fn imu_message(header: Header, data: &Bound<'_, PyAny>) -> PyResult<Imu> {
    let orientation = data
        .call_method1("get", ("orientation",))?
        .extract::<Option<[f64; 4]>>()?;
    let [w, x, y, z] = orientation.unwrap_or([0.0; 4]);
    let [ax, ay, az] = data.get_item("lin_acc")?.extract::<[f64; 3]>()?;
    let [gx, gy, gz] = data.get_item("ang_vel")?.extract::<[f64; 3]>()?;
    let mut imu = Imu {
        header,
        orientation: Quaternion { x, y, z, w },
        angular_velocity: Vector3 {
            x: gx,
            y: gy,
            z: gz,
        },
        linear_acceleration: Vector3 {
            x: ax,
            y: ay,
            z: az,
        },
        ..Default::default()
    };
    if orientation.is_none() {
        imu.orientation_covariance[0] = -1.0;
    }
    Ok(imu)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sensor_qos_keeps_ten_reliable_volatile_samples() {
        use r2r::qos::{DurabilityPolicy, HistoryPolicy, ReliabilityPolicy};

        let qos = sensor_qos();
        assert_eq!(qos.history, HistoryPolicy::KeepLast);
        assert_eq!(qos.depth, 10);
        assert_eq!(qos.reliability, ReliabilityPolicy::Reliable);
        assert_eq!(qos.durability, DurabilityPolicy::Volatile);
    }

    fn header() -> Header {
        Header {
            stamp: stamp(1.25),
            frame_id: "sensor".into(),
        }
    }

    #[test]
    fn rgb_and_camera_info_share_geometry_and_header() {
        pyo3::prepare_freethreaded_python();
        Python::with_gil(|py| {
            let data = py
                .eval(
                    c"memoryview(bytes(range(18))).cast('B', (2, 3, 3))",
                    None,
                    None,
                )
                .unwrap();
            let (native, info) = image_message(header(), &data, false, Some(90.0)).unwrap();
            let image = Image::from_native(&native);
            assert_eq!((image.height, image.width, image.step), (2, 3, 9));
            assert_eq!(image.encoding, "rgb8");
            assert_eq!(image.data, (0..18).collect::<Vec<u8>>());
            assert_eq!(image.header, info.header);
            assert_eq!((info.height, info.width), (2, 3));
            assert!((info.k[0] - 1.0).abs() < 1e-12);
            assert_eq!((info.k[2], info.k[5]), (1.5, 1.0));
        });
    }

    #[test]
    fn depth_preserves_float_pixels() {
        pyo3::prepare_freethreaded_python();
        Python::with_gil(|py| {
            let data = py.eval(c"memoryview(__import__('struct').pack('ff', 1.5, float('inf'))).cast('f', (1, 2))", None, None).unwrap();
            let (native, info) = image_message(header(), &data, true, None).unwrap();
            let image = Image::from_native(&native);
            assert_eq!((image.height, image.width, image.step), (1, 2, 8));
            assert_eq!(image.encoding, "32FC1");
            assert_eq!(
                image.data,
                [1.5_f32.to_ne_bytes(), f32::INFINITY.to_ne_bytes()].concat()
            );
            assert_eq!(info.k, vec![0.0; 9]);
        });
    }

    #[test]
    fn scan_reorders_ranges_and_encodes_no_return() {
        pyo3::prepare_freethreaded_python();
        Python::with_gil(|py| {
            let data = py.eval(c"{k: __import__('array').array('f', v) for k, v in [('angles', [0.5, 0, -0.5]), ('ranges', [2, -1, 3])]}", None, None).unwrap();
            let native = scan_message(header(), &data, None).unwrap();
            let scan = LaserScan::from_native(&native);
            assert_eq!(scan.ranges, vec![3.0, f32::INFINITY, 2.0]);
            assert!((scan.angle_min + 0.5).abs() < 1e-6);
            assert!((scan.angle_max - 0.5).abs() < 1e-6);
            assert!((scan.angle_increment - 0.5).abs() < 1e-6);
        });
    }

    #[test]
    fn point_cloud_encodes_xyz_in_the_sensor_frame() {
        pyo3::prepare_freethreaded_python();
        Python::with_gil(|py| {
            let data = py
                .eval(
                    c"memoryview(__import__('struct').pack('fff', 2, 4, 6)).cast('f', (1, 3))",
                    None,
                    None,
                )
                .unwrap();
            let pose = (
                [1.0, 2.0, 3.0],
                [0.0, -1.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0],
            );
            let native = points_message(header(), &data, Some(pose)).unwrap();
            let cloud = PointCloud2::from_native(&native);
            assert_eq!(
                (cloud.width, cloud.height, cloud.point_step, cloud.row_step),
                (1, 1, 12, 12)
            );
            assert_eq!(
                cloud
                    .fields
                    .iter()
                    .map(|field| field.offset)
                    .collect::<Vec<_>>(),
                [0, 4, 8]
            );
            assert_eq!(
                cloud.data,
                [2.0_f32, -1.0, 3.0].map(f32::to_ne_bytes).concat()
            );
        });
    }

    #[test]
    fn imu_marks_missing_or_none_orientation_unknown() {
        pyo3::prepare_freethreaded_python();
        Python::with_gil(|py| {
            let data = py
                .eval(c"{'lin_acc': [5, 6, 7], 'ang_vel': [8, 9, 10]}", None, None)
                .unwrap();
            for explicit_none in [false, true] {
                if explicit_none {
                    data.set_item("orientation", py.None()).unwrap();
                }
                let result = imu_message(header(), &data);
                assert!(result.is_ok(), "{result:?}");
                let imu = result.unwrap();
                let q = imu.orientation;
                assert_eq!([q.x, q.y, q.z, q.w], [0.0; 4]);
                assert_eq!(imu.orientation_covariance[0], -1.0);
            }
        });
    }

    #[test]
    fn imu_reorders_quaternion_and_preserves_vectors() {
        pyo3::prepare_freethreaded_python();
        Python::with_gil(|py| {
            let data = py
                .eval(
                    c"{'orientation': [1, 2, 3, 4], 'lin_acc': [5, 6, 7], 'ang_vel': [8, 9, 10]}",
                    None,
                    None,
                )
                .unwrap();
            let imu = imu_message(header(), &data).unwrap();
            assert_eq!(
                imu.orientation,
                Quaternion {
                    x: 2.0,
                    y: 3.0,
                    z: 4.0,
                    w: 1.0
                }
            );
            assert_eq!(
                imu.linear_acceleration,
                Vector3 {
                    x: 5.0,
                    y: 6.0,
                    z: 7.0
                }
            );
            assert_eq!(
                imu.angular_velocity,
                Vector3 {
                    x: 8.0,
                    y: 9.0,
                    z: 10.0
                }
            );
            assert_eq!(imu.orientation_covariance, [0.0; 9]);
            assert_eq!(imu.header, header());
        });
    }
}
