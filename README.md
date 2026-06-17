# AWS EC2 API Wrapper

Small Docker API for n8n. It exposes fixed read-only HTTP endpoints that call
AWS CLI inside the container. It mounts the host `~/.aws` directory as read-only.

It intentionally does not expose a generic command runner.

## Files

- `Dockerfile`: builds from the official AWS CLI image and starts FastAPI.
- `docker-compose.yml`: mounts `${HOME}/.aws` into `/root/.aws:ro`.
- `.env.example`: copy to `.env` and set your token/profile.
- `app.py`: API implementation.

## Start

```bash
cp .env.example .env
```

Edit `.env`:

```env
API_TOKEN=replace-with-a-long-random-token
AWS_DEFAULT_REGION=ap-northeast-1
AWS_PROFILE=default
ALLOWED_AWS_PROFILES=default
```

Start:

```bash
docker compose up -d --build
```

## Test

Check that the mounted AWS profile works:

```bash
docker exec -it ec2-api aws sts get-caller-identity
```

Call the API:

```bash
curl -H "Authorization: Bearer replace-with-a-long-random-token" \
  "http://localhost:8088/ec2/instances?region=ap-northeast-1"
```

Use a different AWS profile:

```bash
curl -H "Authorization: Bearer replace-with-a-long-random-token" \
  "http://localhost:8088/ec2/instances?region=ap-northeast-1&profile=prod-readonly"
```

## Endpoints

- `GET /health`
- `GET /aws/whoami?profile=default`
- `GET /ec2/instances?region=ap-northeast-1&profile=default`
- `GET /ec2/volumes?region=ap-northeast-1&profile=default`
- `GET /ec2/addresses?region=ap-northeast-1&profile=default`

All endpoints except `/health` require:

```text
Authorization: Bearer YOUR_API_TOKEN
```

## n8n HTTP Request

- Method: `GET`
- URL: `http://YOUR_HOST:8088/ec2/instances?region=ap-northeast-1`
- Header:
  - `Authorization`: `Bearer YOUR_API_TOKEN`
- Response format: `JSON`

If you want n8n to switch profiles, add the query parameter:

```text
profile=prod-readonly
```

Then allow it in `.env`:

```env
ALLOWED_AWS_PROFILES=default,prod-readonly,dev-readonly
```

## Minimal IAM Policy

Use a read-only IAM user/profile. Do not use an admin key.

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ec2:DescribeInstances",
        "ec2:DescribeVolumes",
        "ec2:DescribeAddresses"
      ],
      "Resource": "*"
    }
  ]
}
```

## Security Notes

- Keep the `~/.aws` mount read-only.
- Use a long random `API_TOKEN`.
- Keep this API private, behind LAN/VPN/Cloudflare Access/Nginx allowlist.
- Add only fixed endpoints for allowed AWS operations.
- Never expose `/run?cmd=...` or any generic shell execution endpoint.
