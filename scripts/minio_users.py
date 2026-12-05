#!/usr/bin/env python3
"""Per-service MinIO users for production (B3 5-4; plan C11 section 4).

core reads and writes the public bucket `products`; ai reads and writes the private bucket
`tryon` and reads `products`. Neither service holds the root account. Safe to run again: the
buckets and policies are created or overwritten, the users get the secret keys given now, and a
policy is attached only when it is not attached yet.

Environment (deploy.sh minio-users passes it from /srv/mirra/env/infra.env):
    MINIO_ENDPOINT            host:port of the server (default 127.0.0.1:9000)
    MINIO_SECURE              true for https (default false)
    MINIO_ROOT_USER, MINIO_ROOT_PASSWORD
    MINIO_CORE_ACCESS_KEY     default mirra-core; MinIO access keys are 3-20 characters
    MINIO_CORE_SECRET_KEY     8-40 characters
    MINIO_AI_ACCESS_KEY       default mirra-ai
    MINIO_AI_SECRET_KEY

Run on the server (core image, which ships the `minio` package):
    ./deploy.sh minio-users
or from a checkout against a reachable server:
    uv run --project core_api python scripts/minio_users.py [--print-policies]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass

from minio import Minio
from minio.credentials import StaticProvider
from minio.minioadmin import MinioAdmin

PRODUCTS = "products"  # public read, written by core (B3 5-2)
TRYON = "tryon"  # private, signed URLs only (B3 5-2)

# HeadBucket (bucket_exists) needs s3:ListBucket; the services create their bucket when it is
# missing and core sets the anonymous-read policy on `products` at first use (core storage.py).
_BUCKET_RW = ["s3:GetBucketLocation", "s3:ListBucket", "s3:CreateBucket"]
_OBJECT_RW = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"]


@dataclass(frozen=True)
class ServiceUser:
    name: str  # policy name
    access_key: str
    secret_key: str
    policy: dict


def _statement(actions: list[str], resources: list[str]) -> dict:
    return {"Effect": "Allow", "Action": actions, "Resource": resources}


def core_policy() -> dict:
    bucket = f"arn:aws:s3:::{PRODUCTS}"
    return {
        "Version": "2012-10-17",
        "Statement": [
            _statement([*_BUCKET_RW, "s3:GetBucketPolicy", "s3:PutBucketPolicy"], [bucket]),
            _statement(_OBJECT_RW, [f"{bucket}/*"]),
        ],
    }


def ai_policy() -> dict:
    tryon, products = f"arn:aws:s3:::{TRYON}", f"arn:aws:s3:::{PRODUCTS}"
    return {
        "Version": "2012-10-17",
        "Statement": [
            _statement(_BUCKET_RW, [tryon]),
            _statement(_OBJECT_RW, [f"{tryon}/*"]),
            _statement(["s3:GetBucketLocation", "s3:ListBucket"], [products]),
            _statement(["s3:GetObject"], [f"{products}/*"]),
        ],
    }


def _require(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise SystemExit(f"minio_users: {name} is not set")
    return value


def _check_keys(user: ServiceUser) -> None:
    if not 3 <= len(user.access_key) <= 20:
        raise SystemExit(f"minio_users: access key {user.access_key!r} must be 3-20 characters")
    if not 8 <= len(user.secret_key) <= 40:
        raise SystemExit(
            f"minio_users: the secret key of {user.access_key!r} must be 8-40 characters"
        )


def service_users() -> list[ServiceUser]:
    users = [
        ServiceUser(
            "mirra-core",
            os.environ.get("MINIO_CORE_ACCESS_KEY") or "mirra-core",
            _require("MINIO_CORE_SECRET_KEY"),
            core_policy(),
        ),
        ServiceUser(
            "mirra-ai",
            os.environ.get("MINIO_AI_ACCESS_KEY") or "mirra-ai",
            _require("MINIO_AI_SECRET_KEY"),
            ai_policy(),
        ),
    ]
    for user in users:
        _check_keys(user)
    return users


def attached_policies(admin: MinioAdmin, access_key: str) -> set[str]:
    info = json.loads(admin.user_info(access_key))
    return {name for name in (info.get("policyName") or "").split(",") if name}


def apply(endpoint: str, secure: bool, root_user: str, root_password: str) -> None:
    users = service_users()
    client = Minio(endpoint, access_key=root_user, secret_key=root_password, secure=secure)
    for bucket in (PRODUCTS, TRYON):
        if client.bucket_exists(bucket):
            print(f"bucket {bucket}: exists")
        else:
            client.make_bucket(bucket)
            print(f"bucket {bucket}: created")

    admin = MinioAdmin(
        endpoint=endpoint,
        credentials=StaticProvider(root_user, root_password),
        secure=secure,
    )
    for user in users:
        admin.policy_add(user.name, policy=user.policy)
        print(f"policy {user.name}: written")
        admin.user_add(user.access_key, user.secret_key)
        print(f"user {user.access_key}: secret key set")
        if user.name in attached_policies(admin, user.access_key):
            print(f"user {user.access_key}: policy {user.name} already attached")
        else:
            admin.attach_policy([user.name], user=user.access_key)
            print(f"user {user.access_key}: policy {user.name} attached")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--print-policies", action="store_true", help="print the two policies and exit"
    )
    args = parser.parse_args(argv)
    if args.print_policies:
        print(json.dumps({"mirra-core": core_policy(), "mirra-ai": ai_policy()}, indent=2))
        return 0
    apply(
        os.environ.get("MINIO_ENDPOINT") or "127.0.0.1:9000",
        (os.environ.get("MINIO_SECURE") or "false").lower() == "true",
        _require("MINIO_ROOT_USER"),
        _require("MINIO_ROOT_PASSWORD"),
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
