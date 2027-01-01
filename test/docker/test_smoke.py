import json
import os
import re
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]


def smoke(tmp_path, host_peers=False, **settings):
    docker = tmp_path / "docker"
    docker.write_text("""#!/usr/bin/env python3
import json
from pathlib import Path
import sys

args = sys.argv[1:]
with Path(__file__).with_name("calls").open("a") as log:
    print(json.dumps(args), file=log)
if args[:2] == ["image", "inspect"]:
    print(Path("config/mujoco.sha").read_text().strip())
elif args[0] == "run" and "ROS_STATIC_PEERS=external" in args:
    print("ros_io error: ROS_STATIC_PEERS requires ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET", file=sys.stderr)
    sys.exit(1)
elif args[:2] == ["run", "-d"]:
    Path(__file__).with_name("expected").write_text(str(int("ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET" in args)))
    print("sim")
elif args[0] == "inspect":
    print("true" if "Running" in args[2] else "sim")
elif args[0] == "run" and "ros:jazzy" in args and args[-1] == "1":
    state = Path(__file__).with_name("expected")
    if "ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT" in args:
        state.write_text("1")
    print("received", state.read_text(), state.read_text())
elif args == ["logs", "sim"]:
    print("ready")
    if Path(__file__).with_name("expected").read_text() == "1":
        print("moved 1")
elif args == ["wait", "sim"]:
    print(0)
""")
    docker.chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}", "TMPDIR": str(tmp_path)}
    if host_peers:
        env["MJ_SMOKE_HOST_PEERS"] = "1"
    env.update({f"MUJOCO_ROS_IO_DOCKER_{key}": value for key, value in settings.items()})
    result = subprocess.run(["bash", "test/docker/smoke.sh"], cwd=ROOT, env=env,
                            capture_output=True, text=True)
    log = tmp_path / "calls"
    return result, [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


@pytest.mark.parametrize("builder", ["", "worker_1"])
@pytest.mark.parametrize("prefix", ["", "local/team"])
@pytest.mark.parametrize("labels", ["", "a=1 b=x=y"])
def test_smoke_argv(tmp_path, builder, prefix, labels):
    settings = dict(BUILDER=builder, IMAGE_PREFIX=prefix, LABELS=labels)
    result, calls = smoke(tmp_path, **{k: v for k, v in settings.items() if v})
    assert result.returncode == 0, result.stderr
    builds = [args for args in calls if args[0] in ("build", "buildx")]
    runs = [args for args in calls if args[0] == "run"]
    assert len(builds) == 3
    assert not any("--network" in args and args[args.index("--network") + 1] == "host" for args in runs)
    assert len(runs) == 26
    for args in runs:
        assert "--ipc" not in args
        if "ros:jazzy" in args and "container:sim" in args:
            assert args[args.index("--user") + 1].split(":")[0] not in ("1000", "1001")
            assert "ROS_AUTOMATIC_DISCOVERY_RANGE=SYSTEM_DEFAULT" in args
            assert "FASTRTPS_DEFAULT_PROFILES_FILE=/fastdds-localhost.xml" in args
    command = ["buildx", "build", "--builder", builder, "--load"] if builder else ["build"]
    for args in builds:
        assert args[:len(command)] == command
    layer, plain, noble = [args[args.index("-t") + 1] for args in builds]
    assert layer.startswith((prefix or "mujoco-ros-io") + ":")
    assert plain.startswith((prefix + "-noble" if prefix else "mujoco-noble") + ":")
    assert noble == layer + "-noble"
    for args in builds + runs:
        assert [args[i + 1] for i, arg in enumerate(args) if arg == "--label"] == labels.split()
    assert "MUJOCO_IMAGE=" + ("smoke-noble" if builder else plain) in builds[2]
    assert sum(layer in args for args in runs) == 12
    assert sum(noble in args for args in runs) == 5
    assert calls[-1] == ["image", "rm", noble, plain, layer]


@pytest.mark.parametrize("key,value", [
    ("LABELS", "ok=1 missing"), ("LABELS", "=empty"),
    ("BUILDER", "bad name"), ("IMAGE_PREFIX", "Bad/tag:invalid"),
])
def test_invalid_setting(tmp_path, key, value):
    result, calls = smoke(tmp_path, **{key: value})
    assert result.returncode != 0
    assert f"MUJOCO_ROS_IO_DOCKER_{key}" in result.stderr
    assert not calls


def test_no_fixed_issue_owner():
    files = [*ROOT.glob("test/**/*.sh"), ROOT / ".github/workflows/main.yaml",
             ROOT / "doc/integration/README.md"]
    for path in files:
        assert not re.search(r"owner=mujoco_ros_io-\d+", path.read_text()), path


def test_smoke_host_peers(tmp_path):
    result, _ = smoke(tmp_path, host_peers=True)
    assert result.returncode == 0, result.stderr
    assert "host local LOCALHOST static clock=0/1" in result.stdout
    assert "host local SUBNET static clock=1/1" in result.stdout
    assert "host shared LOCALHOST auto clock=1/1" in result.stdout


def test_localhost_transport():
    import xml.etree.ElementTree as ET
    from ipaddress import IPv4Address

    profile = ET.parse(ROOT / "config/fastdds-localhost.xml")
    rtps = profile.find("participant[@is_default_profile='true']/rtps")
    assert rtps.findtext("useBuiltinTransports") == "false"
    transports = {item.findtext("transport_id"): item
                  for item in profile.findall("transport_descriptors/transport_descriptor")}
    transport_id, = rtps.findall("userTransports/transport_id")
    transport = transports[transport_id.text]
    assert transport.findtext("type") == "UDPv4"
    assert transport.findtext("maxInitialPeersRange") == "32"
    address, = transport.findall("interfaceWhiteList/*")
    assert IPv4Address(address.text).is_loopback
    assert rtps.find("builtin/metatrafficUnicastLocatorList/locator/udpv4") is not None
    assert rtps.findtext("builtin/initialPeersList/locator/udpv4/address") == "localhost"


BUILTIN = "/etc/mujoco_ros_io/fastdds-localhost.xml"
WARNING = "ros_io warning: custom Fast DDS profile {path}; isolation is the user's responsibility"
ERROR = "ros_io error: ROS_STATIC_PEERS requires ROS_AUTOMATIC_DISCOVERY_RANGE=SUBNET"


def entrypoint(**settings):
    command = ["bash", "-ec"]
    if os.geteuid() == 0:
        command = ["setpriv", "--bounding-set=-dac_override,-dac_read_search", *command]
    return subprocess.run([*command, r"""
        source() { export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST; }
        . script/ros-io-entrypoint.sh
        test -z "${ROS_DISCOVERY_SERVER+x}" && test -z "${ROS_LOCALHOST_ONLY+x}" || exit 2
        test "$RMW_IMPLEMENTATION" = rmw_fastrtps_cpp
        printf '%s\n' "$ROS_AUTOMATIC_DISCOVERY_RANGE" "$ROS_DOMAIN_ID" \
            "${FASTRTPS_DEFAULT_PROFILES_FILE:-}" "${ROS_STATIC_PEERS:-}"
    """], cwd=ROOT, env=dict(PATH=os.environ["PATH"], **settings), capture_output=True, text=True)


def test_default_localhost():
    result = entrypoint()
    assert result.returncode == 0
    assert result.stdout.splitlines() == ["SYSTEM_DEFAULT", "0", BUILTIN, ""]
    assert result.stderr.splitlines() == [f"ros_io discovery: range=LOCALHOST domain=0 profile={BUILTIN}"]


def test_explicit_subnet():
    result = entrypoint(ROS_AUTOMATIC_DISCOVERY_RANGE="SUBNET")
    assert result.returncode == 0
    assert result.stdout.splitlines() == ["SUBNET", "0", "", ""]
    assert result.stderr.splitlines() == ["ros_io discovery: range=SUBNET domain=0 profile=none"]


def test_removed_override():
    result = entrypoint(MJ_ROS_DISCOVERY_RANGE="SUBNET")
    assert result.returncode == 0
    assert result.stdout.splitlines() == ["SYSTEM_DEFAULT", "0", BUILTIN, ""]


@pytest.mark.parametrize("profile", ["", "/custom.xml"])
def test_reject_local_peers(profile):
    result = entrypoint(ROS_STATIC_PEERS="alpha;beta", FASTRTPS_DEFAULT_PROFILES_FILE=profile)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.splitlines() == [ERROR]


def test_subnet_peers():
    result = entrypoint(ROS_AUTOMATIC_DISCOVERY_RANGE="SUBNET", ROS_STATIC_PEERS="alpha;beta")
    assert result.returncode == 0
    assert result.stdout.splitlines() == ["SUBNET", "0", "", "alpha;beta"]


@pytest.mark.parametrize("mode", ["LOCALHOST", "SUBNET"])
def test_custom_profile(mode, tmp_path):
    path = str(tmp_path / "custom profile.xml")
    Path(path).write_text("<profiles/>")
    result = entrypoint(ROS_DOMAIN_ID="0", ROS_AUTOMATIC_DISCOVERY_RANGE=mode, FASTRTPS_DEFAULT_PROFILES_FILE=path)
    assert result.returncode == 0
    assert result.stdout.splitlines() == [mode, "0", path, ""]
    assert result.stderr.splitlines() == [WARNING.format(path=path), f"ros_io discovery: range={mode} domain=0 profile={path}"]


@pytest.mark.parametrize("filename, logged", [
    ("custom\nros_io discovery: forged.xml", r"custom\nros_io discovery: forged.xml"),
    (r"custom\profile.xml", r"custom\\profile.xml"),
])
def test_custom_profile_escaping(tmp_path, filename, logged):
    path = tmp_path / filename
    path.write_text("<profiles/>")
    result = entrypoint(FASTRTPS_DEFAULT_PROFILES_FILE=str(path))
    assert result.returncode == 0
    assert result.stdout == f"LOCALHOST\n0\n{path}\n\n"
    escaped = tmp_path / logged
    assert result.stderr.splitlines() == [
        WARNING.format(path=escaped),
        f"ros_io discovery: range=LOCALHOST domain=0 profile={escaped}",
    ]


def test_discovery_log():
    result = entrypoint(ROS_DOMAIN_ID="0", ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST")
    assert result.returncode == 0
    assert result.stderr.splitlines() == [f"ros_io discovery: range=LOCALHOST domain=0 profile={BUILTIN}"]


@pytest.mark.parametrize("name", [
    "ROS_AUTOMATIC_DISCOVERY_RANGE", "ROS_DOMAIN_ID", "ROS_STATIC_PEERS",
    "FASTRTPS_DEFAULT_PROFILES_FILE", "ROS_DISCOVERY_SERVER", "ROS_LOCALHOST_ONLY",
    "RMW_IMPLEMENTATION",
])
def test_empty_is_unset(name):
    result = entrypoint(**{name: ""})
    assert result.returncode == 0
    assert result.stdout.splitlines() == ["SYSTEM_DEFAULT", "0", BUILTIN, ""]
    assert result.stderr.splitlines() == [f"ros_io discovery: range=LOCALHOST domain=0 profile={BUILTIN}"]


def test_explicit_builtin():
    result = entrypoint(ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST", FASTRTPS_DEFAULT_PROFILES_FILE=BUILTIN)
    assert result.returncode == 0
    assert result.stdout.splitlines() == ["SYSTEM_DEFAULT", "0", BUILTIN, ""]
    assert result.stderr.splitlines() == [f"ros_io discovery: range=LOCALHOST domain=0 profile={BUILTIN}"]


def rejected(message, **settings):
    result = entrypoint(**settings)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == f"ros_io error: {message}\n"


@pytest.mark.parametrize("name,message", [
    ("ROS_AUTOMATIC_DISCOVERY_RANGE", "invalid ROS_AUTOMATIC_DISCOVERY_RANGE '{}'; use LOCALHOST or SUBNET"),
    ("ROS_DOMAIN_ID", "invalid ROS_DOMAIN_ID '{}'; use an integer from 0 to 232"),
    ("RMW_IMPLEMENTATION", "unsupported RMW_IMPLEMENTATION '{}'; use rmw_fastrtps_cpp"),
    ("FASTRTPS_DEFAULT_PROFILES_FILE", "cannot read Fast DDS profile {}"),
])
@pytest.mark.parametrize("value,escaped", [
    ("1\nros_io discovery: range=LOCALHOST domain=0 profile=x", r"1\nros_io discovery: range=LOCALHOST domain=0 profile=x"),
    ("路徑\\n", r"路徑\\n"),
    ("\x85", r"\x85"),
    ("\t\r\x01\x0b\x1f\x7f\x80\x9f\u2028\u2029", r"\t\r\x01\x0b\x1f\x7f\x80\x9f\u2028\u2029"),
])
def test_error_escaping(name, message, value, escaped):
    rejected(message.format(escaped), **{name: value})


@pytest.mark.parametrize("value", ["OFF", "SYSTEM_DEFAULT", "subnet"])
def test_invalid_range(value):
    rejected(f"invalid ROS_AUTOMATIC_DISCOVERY_RANGE '{value}'; use LOCALHOST or SUBNET",
             ROS_AUTOMATIC_DISCOVERY_RANGE=value)


@pytest.mark.parametrize("kind", ["missing", "directory", "unreadable"])
def test_bad_profile(tmp_path, kind):
    path = tmp_path / kind
    if kind == "directory":
        path.mkdir()
    if kind == "unreadable":
        path.touch(mode=0)
    rejected(f"cannot read Fast DDS profile {path}", FASTRTPS_DEFAULT_PROFILES_FILE=str(path))


def test_discovery_server():
    rejected("ROS_DISCOVERY_SERVER is not supported; unset it", ROS_DISCOVERY_SERVER="server")


def test_localhost_only():
    rejected("ROS_LOCALHOST_ONLY is not supported; use ROS_AUTOMATIC_DISCOVERY_RANGE", ROS_LOCALHOST_ONLY="0")


def test_server_first():
    rejected("ROS_DISCOVERY_SERVER is not supported; unset it", ROS_DISCOVERY_SERVER="server", ROS_LOCALHOST_ONLY="1")


def test_other_rmw():
    rejected("unsupported RMW_IMPLEMENTATION 'rmw_cyclonedds_cpp'; use rmw_fastrtps_cpp",
             RMW_IMPLEMENTATION="rmw_cyclonedds_cpp")


@pytest.mark.parametrize("value", ["00", "010", "08", "-1", "233", "1.5", "abc", "18446744073709551616", " "])
def test_invalid_domain(value):
    rejected(f"invalid ROS_DOMAIN_ID '{value}'; use an integer from 0 to 232", ROS_DOMAIN_ID=value)


@pytest.mark.parametrize("value", ["0", "8", "10", "232"])
def test_valid_domain(value):
    result = entrypoint(ROS_DOMAIN_ID=value, RMW_IMPLEMENTATION="rmw_fastrtps_cpp")
    assert result.returncode == 0
    assert result.stdout.splitlines() == ["SYSTEM_DEFAULT", value, BUILTIN, ""]
    assert result.stderr.splitlines() == [f"ros_io discovery: range=LOCALHOST domain={value} profile={BUILTIN}"]


@pytest.mark.parametrize("mode", ["LOCALHOST", "SUBNET"])
def test_mj_up_sources_entrypoint_again(mode):
    result = subprocess.run(["bash", "-ec", """
        source() { export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST; }
        . script/ros-io-entrypoint.sh
        . script/ros-io-entrypoint.sh
        echo "$ROS_AUTOMATIC_DISCOVERY_RANGE"
    """], cwd=ROOT, env=dict(PATH=os.environ["PATH"], ROS_AUTOMATIC_DISCOVERY_RANGE=mode),
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == ("SYSTEM_DEFAULT" if mode == "LOCALHOST" else mode)
    assert result.stderr.splitlines() == [
        f"ros_io discovery: range={mode} domain=0 profile={BUILTIN if mode == 'LOCALHOST' else 'none'}"
    ]
