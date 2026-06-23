# AWS CLI API

用 FastAPI 包一層固定用途的 AWS CLI HTTP API，主要給 **n8n、內部工具或自動化流程**讀取 AWS EC2 inventory。

它不是通用 shell runner：外部不能傳任意 AWS CLI 指令進來執行，只能呼叫專案內定義好的 endpoint。

## 功能摘要

- 使用 Docker 執行 AWS CLI + FastAPI
- 透過 Bearer token 保護 API（`/health` 除外）
- 支援多組 AWS profile，並用 `ALLOWED_AWS_PROFILES` 做白名單限制
- 查詢目前 AWS identity（STS caller identity）
- 查詢 EC2 instances、EBS volumes、Elastic IP addresses
- 支援批次查詢多組 `profile:region`，適合 n8n 匯總多帳號 / 多區域資料

## 專案結構

```text
.
├── app.py              # FastAPI API 主程式與 AWS CLI wrapper
├── Dockerfile          # 建立含 AWS CLI、FastAPI、Uvicorn 的 image
├── docker-compose.yml  # 啟動 API container，掛載主機 AWS credentials
├── .env                # 本機環境變數；若含真實 token/credential 請不要提交
└── README.md           # 使用說明
```

## 架構與安全模型

```mermaid
flowchart LR
    Client["n8n / internal tool"] -->|"HTTP + Bearer token"| API["FastAPI container"]
    API -->|"subprocess: aws cli"| AWSCLI["AWS CLI"]
    AWSCLI -->|"read-only mount"| Creds["/root/.aws"]
    AWSCLI --> AWS["AWS APIs"]
```

安全設計重點：

1. **固定 endpoint**：API 只組合專案內允許的 AWS CLI command。
2. **profile 白名單**：只能使用 `ALLOWED_AWS_PROFILES` 內的 profile。
3. **region / profile 格式檢查**：避免把外部輸入直接變成任意 shell 參數。
4. **AWS credentials 唯讀掛載**：主機 `.aws` 以 `:ro` 掛進 container。
5. **不建議公開到 Internet**：請放在 LAN、VPN、Cloudflare Access、Nginx allowlist 等保護後面。

## 前置需求

- Docker / Docker Compose
- 主機上已設定 AWS CLI profile，例如：

```text
~/.aws/config
~/.aws/credentials
```

> `docker-compose.yml` 目前預設掛載 `/home/cary_yu/.aws:/root/.aws:ro`。  
> 如果部署主機使用者不是 `cary_yu`，請先把路徑改成實際的 AWS credentials 位置，例如 `/home/ubuntu/.aws:/root/.aws:ro`。

## 環境變數

在專案目錄建立 `.env`：

```env
API_TOKEN=請換成一組很長的隨機token
AWS_DEFAULT_REGION=ap-northeast-1
AWS_PROFILE=default
ALLOWED_AWS_PROFILES=default,fit-hk,fit-sr-cdn
```

| 變數 | 必填 | 說明 |
| --- | --- | --- |
| `API_TOKEN` | 是 | 呼叫 API 時使用的 Bearer token |
| `AWS_DEFAULT_REGION` | 否 | 沒指定 `region` 時使用的預設 AWS region |
| `AWS_PROFILE` | 否 | 沒指定 `profile` 時使用的預設 AWS profile |
| `ALLOWED_AWS_PROFILES` | 否 | 允許 API 使用的 profile 白名單，多個用逗號分隔 |

如果 request 指定的 profile 不在 `ALLOWED_AWS_PROFILES`，API 會回傳：

```json
{"detail":"Profile is not allowed"}
```

## 啟動服務

```bash
docker compose up -d --build
```

查看狀態：

```bash
docker ps -a
```

正常狀態應該看到 `ec2-api` 是 `Up`，不是一直 `Restarting`。

查看 log：

```bash
docker logs -f ec2-api
```

停止服務：

```bash
docker compose down
```

## 驗證 AWS profile

進 container 直接測 AWS CLI：

```bash
docker exec -it ec2-api aws sts get-caller-identity --profile fit-hk
docker exec -it ec2-api aws sts get-caller-identity --profile fit-sr-cdn
```

如果出現：

```text
The config profile (...) could not be found
```

代表 container 沒有讀到正確的 `.aws` 檔案。可以檢查：

```bash
docker exec -it ec2-api grep '^\[' /root/.aws/config
docker exec -it ec2-api grep '^\[' /root/.aws/credentials
```

若看不到 profile，請確認 `docker-compose.yml` 的 volume 是否指到正確主機路徑：

```yaml
volumes:
  - /home/cary_yu/.aws:/root/.aws:ro
```

修改後重建：

```bash
docker compose down
docker compose up -d --build
```

## API 驗證方式

除了 `/health` 以外，所有 endpoint 都需要：

```http
Authorization: Bearer <your-token>
```

建議先把 token 存成 shell 變數，避免每次貼完整 token：

```bash
export API_TOKEN='你的API_TOKEN'
export AUTH_HEADER="Authorization: Bearer ${API_TOKEN}"
```

範例：

```bash
curl -H "$AUTH_HEADER" \
  "http://localhost:8088/aws/whoami?profile=fit-hk"
```

## Endpoints

| Method | Path | Auth | 用途 |
| --- | --- | --- | --- |
| `GET` | `/health` | 不需要 | 健康檢查 |
| `GET` | `/aws/whoami` | 需要 | 查詢目前 AWS caller identity |
| `GET` | `/ec2/instances` | 需要 | 查詢單一 profile + region 的 EC2 instances |
| `GET` | `/ec2/instances/batch` | 需要 | 批次查詢多組 `profile:region` EC2 instances |
| `GET` | `/ec2/volumes` | 需要 | 查詢 EBS volumes |
| `GET` | `/ec2/addresses` | 需要 | 查詢 Elastic IP addresses |

### `GET /health`

健康檢查，不需要 token。

```bash
curl "http://localhost:8088/health"
```

回傳：

```json
{"ok": true}
```

### `GET /aws/whoami`

查詢指定 profile 目前連到哪個 AWS account / IAM identity。

Query parameters：

| 參數 | 必填 | 預設 | 說明 |
| --- | --- | --- | --- |
| `profile` | 否 | `AWS_PROFILE` | AWS CLI profile |

範例：

```bash
curl -H "$AUTH_HEADER" \
  "http://localhost:8088/aws/whoami?profile=fit-hk"
```

### `GET /ec2/instances`

查詢單一 profile + region 的 EC2 instances。

Query parameters：

| 參數 | 必填 | 預設 | 說明 |
| --- | --- | --- | --- |
| `region` | 否 | `AWS_DEFAULT_REGION` | AWS region |
| `profile` | 否 | `AWS_PROFILE` | AWS CLI profile |

範例：

```bash
curl -H "$AUTH_HEADER" \
  "http://localhost:8088/ec2/instances?region=ap-east-1&profile=fit-hk"
```

回傳欄位範例：

```json
[
  {
    "Name": "web-1",
    "InstanceId": "i-xxxxxxxxxxxxxxxxx",
    "State": "running",
    "Type": "t3.micro",
    "PublicIp": "1.2.3.4",
    "PrivateIp": "10.0.0.10",
    "AZ": "ap-east-1a",
    "VpcId": "vpc-xxxxxxxx",
    "SubnetId": "subnet-xxxxxxxx",
    "LaunchTime": "2026-06-17T01:23:45+00:00",
    "Tags": [
      {"Key": "Name", "Value": "web-1"},
      {"Key": "Project", "Value": "fit"},
      {"Key": "Environment", "Value": "prod"}
    ]
  }
]
```

### `GET /ec2/instances/batch`

批次查詢多組 `profile:region`。適合 n8n 一次拉多帳號 / 多區域 inventory。

Query parameters：

| 參數 | 必填 | 格式 | 限制 |
| --- | --- | --- | --- |
| `targets` | 是 | `profile:region,profile:region` | 最多 20 組 |

範例：

```bash
curl -H "$AUTH_HEADER" \
  "http://localhost:8088/ec2/instances/batch?targets=fit-hk:ap-east-1,fit-sr-cdn:ap-northeast-1"
```

回傳格式：

```json
[
  {
    "profile": "fit-hk",
    "region": "ap-east-1",
    "ok": true,
    "count": 2,
    "instances": []
  },
  {
    "profile": "fit-sr-cdn",
    "region": "ap-northeast-1",
    "ok": false,
    "error": "錯誤訊息"
  }
]
```

批次查詢時，單一 target 失敗不會中斷整批；失敗的那組會以 `ok: false` 回傳錯誤內容。

### `GET /ec2/volumes`

查詢 EBS volumes。

Query parameters：

| 參數 | 必填 | 預設 | 說明 |
| --- | --- | --- | --- |
| `region` | 否 | `AWS_DEFAULT_REGION` | AWS region |
| `profile` | 否 | `AWS_PROFILE` | AWS CLI profile |

範例：

```bash
curl -H "$AUTH_HEADER" \
  "http://localhost:8088/ec2/volumes?region=ap-northeast-1&profile=fit-sr-cdn"
```

回傳欄位包含：

- `VolumeId`
- `State`
- `Size`
- `Type`
- `Encrypted`
- `AZ`
- `InstanceId`

### `GET /ec2/addresses`

查詢 Elastic IP addresses。

Query parameters：

| 參數 | 必填 | 預設 | 說明 |
| --- | --- | --- | --- |
| `region` | 否 | `AWS_DEFAULT_REGION` | AWS region |
| `profile` | 否 | `AWS_PROFILE` | AWS CLI profile |

範例：

```bash
curl -H "$AUTH_HEADER" \
  "http://localhost:8088/ec2/addresses?region=ap-northeast-1&profile=fit-sr-cdn"
```

回傳欄位包含：

- `PublicIp`
- `AllocationId`
- `AssociationId`
- `InstanceId`
- `PrivateIpAddress`

## n8n 使用方式

使用 HTTP Request node：

| 設定 | 值 |
| --- | --- |
| Method | `GET` |
| URL | `http://你的主機:8088/ec2/instances/batch?targets=fit-hk:ap-east-1,fit-sr-cdn:ap-northeast-1` |
| Authentication | `None` |
| Send Headers | `true` |
| Header Name | `Authorization` |
| Header Value | `Bearer 你的API_TOKEN` |
| Response Format | `JSON` |

如果要接 Google Sheets，建議後面加一個 Code node，把 batch 結果攤平成列資料。

Google Sheets 欄位建議固定成：

```text
Profile, Region, Name, InstanceId, State, Type, PublicIp, PrivateIp, AZ, VpcId, SubnetId, LaunchTime, TagsText
```

不建議把每個 tag 都拆成動態欄位，因為不同 AWS account 的 tag key 可能大小寫不同、名稱不同，Google Sheets 欄位容易變亂。

## IAM 權限

建議建立 read-only IAM user 或 role，不要使用 admin key。

最小權限範例：

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ReadEc2Inventory",
      "Effect": "Allow",
      "Action": [
        "ec2:DescribeInstances",
        "ec2:DescribeInstanceStatus",
        "ec2:DescribeRegions",
        "ec2:DescribeTags",
        "ec2:DescribeVolumes",
        "ec2:DescribeAddresses"
      ],
      "Resource": "*"
    },
    {
      "Sid": "AllowWhoAmI",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    }
  ]
}
```

注意：多數 EC2 `Describe*` API 不支援針對單一 instance 做 resource-level 限制，所以 `Resource` 通常需要使用 `*`。

如果想快速開始，也可以掛 AWS 內建 policy：

```text
AmazonEC2ReadOnlyAccess
```

但它比上面的自訂 policy 權限更大。

## 常見問題

### `docker: command not found`

代表機器還沒安裝 Docker。請先安裝 Docker Engine 或 Docker Desktop。

### `The config profile (...) could not be found`

代表 container 裡沒有讀到該 AWS profile。請確認：

- 主機 `.aws` 路徑正確
- `docker-compose.yml` 掛載到 `/root/.aws:ro`
- profile 名稱存在於 `/root/.aws/config` 或 `/root/.aws/credentials`

### `403 Profile is not allowed`

代表該 profile 沒有被放進 `.env` 的 `ALLOWED_AWS_PROFILES`。

```env
ALLOWED_AWS_PROFILES=default,fit-hk,fit-sr-cdn
```

修改 `.env` 後重啟：

```bash
docker compose down
docker compose up -d --build
```

### `401 Unauthorized`

代表 API token 錯誤或沒有帶 header。請確認 request 有帶：

```http
Authorization: Bearer <your-token>
```

### `502` AWS CLI error

代表 AWS CLI 執行失敗，API 會把 AWS CLI stderr 的後段內容放進 `detail`。常見原因：

- profile 不存在或 credential 過期
- IAM 權限不足
- region 不正確
- AWS API 暫時性錯誤

### AWS CLI image build 失敗

Dockerfile 目前使用：

```dockerfile
FROM public.ecr.aws/aws-cli/aws-cli:latest
```

如果 build 時抓不到 image，請確認主機能連到 AWS Public ECR，或檢查 DNS / proxy / firewall。

## 維運提醒

- `.aws` 只用唯讀方式掛進 container：`/root/.aws:ro`
- `API_TOKEN` 請用長隨機字串
- 不要把這個 API 直接公開到 Internet
- `ALLOWED_AWS_PROFILES` 只放真的需要被 API 使用的 profile
- 不要加入可以任意執行 shell command 的 endpoint
- 不要使用 AWS admin access key
- `.env` 若包含真實 token，請不要提交到公開 repo
