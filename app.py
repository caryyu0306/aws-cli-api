import json
import os
import re
import subprocess
from typing import Any, Optional

from fastapi import FastAPI, Header, HTTPException, Query


app = FastAPI(title="AWS EC2 API Wrapper")

API_TOKEN = os.getenv("API_TOKEN", "")
DEFAULT_REGION = os.getenv("AWS_DEFAULT_REGION", "ap-northeast-1")
DEFAULT_PROFILE = os.getenv("AWS_PROFILE", "default")
ALLOWED_PROFILES = {
    profile.strip()
    for profile in os.getenv("ALLOWED_AWS_PROFILES", DEFAULT_PROFILE).split(",")
    if profile.strip()
}
REGION_RE = re.compile(r"^[a-z]{2}-[a-z]+-\d+$")
PROFILE_RE = re.compile(r"^[A-Za-z0-9_.@:-]+$")


def require_auth(authorization: Optional[str]) -> None:
    if not API_TOKEN:
        raise HTTPException(status_code=500, detail="API_TOKEN is not set")

    if authorization != f"Bearer {API_TOKEN}":
        raise HTTPException(status_code=401, detail="Unauthorized")


def validate_region(region: str) -> str:
    if not REGION_RE.match(region):
        raise HTTPException(status_code=400, detail="Invalid region")
    return region


def validate_profile(profile: Optional[str]) -> str:
    selected = profile or DEFAULT_PROFILE

    if not PROFILE_RE.match(selected):
        raise HTTPException(status_code=400, detail="Invalid profile")

    if selected not in ALLOWED_PROFILES:
        raise HTTPException(status_code=403, detail="Profile is not allowed")

    return selected


def run_aws_json(args: list[str], profile: str, timeout: int = 60) -> Any:
    cmd = ["aws", "--profile", profile, *args, "--output", "json"]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(status_code=504, detail="AWS CLI timeout") from exc

    if result.returncode != 0:
        raise HTTPException(status_code=502, detail=(result.stderr or "")[-1200:])

    try:
        return json.loads(result.stdout or "null")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=502, detail="AWS CLI returned invalid JSON") from exc


def parse_targets(targets: str) -> list[tuple[str, str]]:
    parsed = []

    for raw_target in targets.split(","):
        target = raw_target.strip()
        if not target:
            continue

        if ":" not in target:
            raise HTTPException(
                status_code=400,
                detail="Each target must use profile:region format",
            )

        profile, region = [part.strip() for part in target.split(":", 1)]
        parsed.append((validate_profile(profile), validate_region(region)))

    if not parsed:
        raise HTTPException(status_code=400, detail="No targets provided")

    if len(parsed) > 20:
        raise HTTPException(status_code=400, detail="Too many targets; maximum is 20")

    return parsed


def describe_instances(profile: str, region: str) -> Any:
    query = (
        "Reservations[].Instances[].{"
        "Name:Tags[?Key==`Name`]|[0].Value,"
        "InstanceId:InstanceId,"
        "State:State.Name,"
        "Type:InstanceType,"
        "PublicIp:PublicIpAddress,"
        "PrivateIp:PrivateIpAddress,"
        "AZ:Placement.AvailabilityZone,"
        "VpcId:VpcId,"
        "SubnetId:SubnetId,"
        "LaunchTime:LaunchTime,"
        "Tags:Tags"
        "}"
    )

    return run_aws_json(
        [
            "ec2",
            "describe-instances",
            "--region",
            region,
            "--query",
            query,
        ],
        profile,
    )


@app.get("/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/aws/whoami")
def whoami(
    profile: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> Any:
    require_auth(authorization)
    selected_profile = validate_profile(profile)
    return run_aws_json(["sts", "get-caller-identity"], selected_profile, timeout=30)


@app.get("/ec2/instances")
def ec2_instances(
    region: str = Query(DEFAULT_REGION),
    profile: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> Any:
    require_auth(authorization)
    region = validate_region(region)
    selected_profile = validate_profile(profile)

    return describe_instances(selected_profile, region)

@app.get("/ec2/instances/batch")
def ec2_instances_batch(
    targets: str = Query(..., description="Comma-separated profile:region pairs"),
    authorization: Optional[str] = Header(default=None),
) -> Any:
    require_auth(authorization)

    results = []
    for profile, region in parse_targets(targets):
        try:
            instances = describe_instances(profile, region)
            results.append(
                {
                    "profile": profile,
                    "region": region,
                    "ok": True,
                    "count": len(instances) if isinstance(instances, list) else None,
                    "instances": instances,
                }
            )
        except HTTPException as exc:
            results.append(
                {
                    "profile": profile,
                    "region": region,
                    "ok": False,
                    "error": exc.detail,
                }
            )

    return results



@app.get("/ec2/volumes")
def ec2_volumes(
    region: str = Query(DEFAULT_REGION),
    profile: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> Any:
    require_auth(authorization)
    region = validate_region(region)
    selected_profile = validate_profile(profile)

    query = (
        "Volumes[].{"
        "VolumeId:VolumeId,"
        "State:State,"
        "Size:Size,"
        "Type:VolumeType,"
        "Encrypted:Encrypted,"
        "AZ:AvailabilityZone,"
        "InstanceId:Attachments[0].InstanceId"
        "}"
    )

    return run_aws_json(
        ["ec2", "describe-volumes", "--region", region, "--query", query],
        selected_profile,
    )


@app.get("/ec2/addresses")
def ec2_addresses(
    region: str = Query(DEFAULT_REGION),
    profile: Optional[str] = Query(default=None),
    authorization: Optional[str] = Header(default=None),
) -> Any:
    require_auth(authorization)
    region = validate_region(region)
    selected_profile = validate_profile(profile)

    query = (
        "Addresses[].{"
        "PublicIp:PublicIp,"
        "AllocationId:AllocationId,"
        "AssociationId:AssociationId,"
        "InstanceId:InstanceId,"
        "PrivateIpAddress:PrivateIpAddress"
        "}"
    )

    return run_aws_json(
        ["ec2", "describe-addresses", "--region", region, "--query", query],
        selected_profile,
    )
