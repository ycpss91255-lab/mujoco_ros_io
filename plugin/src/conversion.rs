use r2r::{builtin_interfaces::msg::Time, sensor_msgs::msg::JointState};

pub fn stamp(seconds: f64) -> Time {
    let nanoseconds = (seconds * 1e9).round() as i64;
    Time {
        sec: nanoseconds.div_euclid(1_000_000_000) as i32,
        nanosec: nanoseconds.rem_euclid(1_000_000_000) as u32,
    }
}

pub fn control(mode: u8, command: &JointState, index: usize) -> Option<f64> {
    let values = match mode {
        1 => &command.position,
        2 => &command.velocity,
        3 => &command.effort,
        _ => return None,
    };
    values.get(index).copied().filter(|value| value.is_finite())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn stamp_carries_rounded_nanoseconds() {
        let time = stamp(1.9999999999);
        assert_eq!((time.sec, time.nanosec), (2, 0));
    }

    #[test]
    fn command_selects_only_the_actuator_field() {
        let command = JointState {
            position: vec![1.0],
            velocity: vec![2.0],
            effort: vec![3.0],
            ..Default::default()
        };
        assert_eq!(control(1, &command, 0), Some(1.0));
        assert_eq!(control(2, &command, 0), Some(2.0));
        assert_eq!(control(3, &command, 0), Some(3.0));
        assert_eq!(control(0, &command, 0), None);
        assert_eq!(control(1, &command, 1), None);
        assert_eq!(
            control(
                2,
                &JointState {
                    velocity: vec![f64::NAN],
                    ..Default::default()
                },
                0
            ),
            None
        );
    }
}
