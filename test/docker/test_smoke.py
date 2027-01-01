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
elif args[:2] == ["run", "-d"]:
    Path(__file__).with_name("expected").write_text(str(int("MJ_ROS_DISCOVERY_RANGE=SUBNET" in args)))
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
    assert len(runs) == 25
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
    assert sum(layer in args for args in runs) == 11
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


REWRITE_LOG = ("LOCALHOST isolation enforced by fastdds-localhost.xml; "
               "ROS_AUTOMATIC_DISCOVERY_RANGE set to SYSTEM_DEFAULT, ROS_STATIC_PEERS ignored")


@pytest.mark.parametrize("discovery,profile,peers,rewrite", [
    ("LOCALHOST", "", "", True),
    ("LOCALHOST", "", "alpha;beta", True),
    ("SUBNET", "", "alpha;beta", False),
    ("SUBNET", "/custom.xml", "alpha;beta", False),
    ("LOCALHOST", "/custom.xml", "alpha;beta", False),
])
def test_entrypoint_discovery(discovery, profile, peers, rewrite):
    env = dict(PATH=os.environ["PATH"], ROS_AUTOMATIC_DISCOVERY_RANGE=discovery,
               ROS_STATIC_PEERS=peers, FASTRTPS_DEFAULT_PROFILES_FILE=profile)
    if discovery == "SUBNET":
        env["MJ_ROS_DISCOVERY_RANGE"] = discovery
    result = subprocess.run(["bash", "-ec", r"""
        source() { :; }
        . script/ros-io-entrypoint.sh
        printf '%s\n' "$ROS_AUTOMATIC_DISCOVERY_RANGE" "$ROS_STATIC_PEERS" "$FASTRTPS_DEFAULT_PROFILES_FILE"
    """], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
    assert result.stderr.splitlines() == ([REWRITE_LOG] if rewrite else [])
    assert result.stdout.splitlines() == [
        "SYSTEM_DEFAULT" if rewrite else discovery,
        peers,
        "/etc/mujoco_ros_io/fastdds-localhost.xml" if rewrite else profile,
    ]
