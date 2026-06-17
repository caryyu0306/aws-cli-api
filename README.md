# AWS CLI API

這是一個給 n8n 或內部工具使用的輕量 API。
API 會在 Docker container 裡執行 AWS CLI，並透過固定的 HTTP endpoint 讀取 AWS EC2 資料。

目前支援：

- 查詢目前 AWS 身份
- 查詢 EC2 instance 清單
- 批次查詢多組 `profile + region`
- 查詢 EBS volume
- 查詢 Elastic IP
- 讀取 EC2 Tags
- 使用不同 AWS profile 切換不同帳號或環境

這個專案不是通用 shell runner，不會讓外部直接傳任意 AWS CLI 指令進來執行。

## 專案檔案

```text
.
├── app.py              # FastAPI API 主程式
├── Dockerfile          # 建立含 AWS CLI、FastAPI、Uvicorn 的 image
├── docker-compose.yml  # 啟動 API container，並掛載主機的 .aws
├── .env                # API token、預設 region、允許的 AWS profile
└── README.md           # 使用說明
```

## 運作方式

主機上的 AWS 設定目錄會被唯讀掛進 container：

```yaml
volumes:
  - /home/cary_yu/.aws:/root/.aws:ro
```

所以 Linux 使用者是 `cary_yu` 時，AWS credential 應該放在：

```text
/home/cary_yu/.aws/config
/home/cary_yu/.aws/credentials
```

container 裡會從 `/root/.aws` 讀取這些 profile。

## 環境變數

請在專案目錄建立 `.env`：

```env
API_TOKEN=請換成一組很長的隨機token
AWS_DEFAULT_REGION=ap-northeast-1
AWS_PROFILE=default
ALLOWED_AWS_PROFILES=default,fit-hk,fit-sr-cdn
```

欄位說明：

| 變數 | 說明 |
| --- | --- |
| `API_TOKEN` | 呼叫 API 時使用的 Bearer token |
| `AWS_DEFAULT_REGION` | 沒有指定 region 時的預設 AWS region |
| `AWS_PROFILE` | 沒有指定 profile 時的預設 AWS profile |
| `ALLOWED_AWS_PROFILES` | API 允許使用的 profile 白名單，多個用逗號分隔 |

如果某個 profile 沒有放進 `ALLOWED_AWS_PROFILES`，API 會回傳 `403 Profile is not allowed`。

## 啟動服務

```bash
docker compose up -d --build
```

查看 container 狀態：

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

## 先確認 AWS profile 是否能用

進 container 測試 AWS CLI：

```bash
docker exec -it ec2-api aws sts get-caller-identity --profile fit-hk
docker exec -it ec2-api aws sts get-caller-identity --profile fit-sr-cdn
```

如果出現：

```text
The config profile (...) could not be found
```

代表 container 沒有讀到正確的 `.aws` 檔案。請檢查：

```bash
docker exec -it ec2-api grep '^\[' /root/.aws/config
docker exec -it ec2-api grep '^\[' /root/.aws/credentials
```

如果 container 裡看不到你的 profile，請確認 `docker-compose.yml` 的 volume 是否指到正確主機路徑：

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

除了 `/health` 以外，所有 endpoint 都需要帶：

```text
Authorization: Bearer 你的API_TOKEN
```

範例：

```bash
curl -H "Authorization: Bearer 你的API_TOKEN" \
  "http://localhost:8088/aws/whoami?profile=fit-hk"
```

## Endpoints

### 健康檢查

```http
GET /health
```

範例：

```bash
curl "http://localhost:8088/health"
```

回傳：

```json
{"ok": true}
```

### 查詢 AWS 身份

```http
GET /aws/whoami?profile=fit-hk
```

範例：

```bash
curl -H "Authorization: Bearer 你的API_TOKEN" \
  "http://localhost:8088/aws/whoami?profile=fit-hk"
```

用途是確認這個 profile 目前連到哪個 AWS account / IAM identity。

### 查詢單一 profile 的 EC2 instances

```http
GET /ec2/instances?region=ap-east-1&profile=fit-hk
```

範例：

```bash
curl -H "Authorization: Bearer 你的API_TOKEN" \
  "http://localhost:8088/ec2/instances?region=ap-east-1&profile=fit-hk"
```

回傳每台 EC2 的主要資訊與完整 Tags：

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

### 批次查詢多組 profile + region

```http
GET /ec2/instances/batch?targets=fit-hk:ap-east-1,fit-sr-cdn:ap-northeast-1
```

範例：

```bash
curl -H "Authorization: Bearer 你的API_TOKEN" \
  "http://localhost:8088/ec2/instances/batch?targets=fit-hk:ap-east-1,fit-sr-cdn:ap-northeast-1"
```

`targets` 格式：

```text
profile:region,profile:region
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
    "ok": true,
    "count": 5,
    "instances": []
  }
]
```

如果某一組 profile 或 region 失敗，API 不會讓整批中斷，而是會在那一組回傳：

```json
{
  "profile": "fit-hk",
  "region": "ap-east-1",
  "ok": false,
  "error": "錯誤訊息"
}
```

單次最多 20 組 targets。

### 查詢 EBS volumes

```http
GET /ec2/volumes?region=ap-northeast-1&profile=fit-sr-cdn
```

範例：

```bash
curl -H "Authorization: Bearer 你的API_TOKEN" \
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

### 查詢 Elastic IP addresses

```http
GET /ec2/addresses?region=ap-northeast-1&profile=fit-sr-cdn
```

範例：

```bash
curl -H "Authorization: Bearer 你的API_TOKEN" \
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

如果要接 Google Sheet，建議後面加一個 Code node，把 batch 結果攤平成列資料。

Google Sheet 欄位建議固定成：

```text
Profile, Region, Name, InstanceId, State, Type, PublicIp, PrivateIp, AZ, VpcId, SubnetId, LaunchTime, TagsText
```

不建議把每個 tag 都拆成動態欄位，因為不同 AWS account 的 tag key 可能大小寫不同、名稱不同，Google Sheet 欄位容易變亂。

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

如果想偷懶，也可以掛 AWS 內建 policy：

```text
AmazonEC2ReadOnlyAccess
```

但它比上面的自訂 policy 權限更大。

## 安全建議

- `.aws` 只用唯讀方式掛進 container：`/root/.aws:ro`
- `API_TOKEN` 請用長一點的隨機字串
- 不要把這個 API 直接公開到 Internet
- 建議放在 LAN、VPN、Cloudflare Access、Nginx allowlist 後面
- `ALLOWED_AWS_PROFILES` 只放真的需要被 API 使用的 profile
- 不要加入可以任意執行 shell command 的 endpoint
- 不要使用 AWS admin access key
- `.env` 若包含真實 token，請避免提交到公開 repo

## 常見問題

### `docker: command not found`

代表機器還沒安裝 Docker。請先安裝 Docker Engine 或 Docker Desktop。

### `The config profile (...) could not be found`

代表 container 裡沒有讀到該 AWS profile。
請確認主機的 `.aws` 路徑是否正確，以及 `docker-compose.yml` 是否掛載到 `/root/.aws:ro`。

### `403 Profile is not allowed`

代表該 profile 沒有被放進 `.env` 的 `ALLOWED_AWS_PROFILES`。

範例：

```env
ALLOWED_AWS_PROFILES=default,fit-hk,fit-sr-cdn
```

修改 `.env` 後重啟：

```bash
docker compose down
docker compose up -d --build
```

### `401 Unauthorized`

代表 API token 錯誤或沒有帶 header。

請確認 curl 或 n8n 有帶：

```text
Authorization: Bearer 你的API_TOKEN
```

### AWS CLI image build 失敗

Dockerfile 目前使用：

```dockerfile
FROM public.ecr.aws/aws-cli/aws-cli:latest
```

如果 build 時抓不到 image，請確認主機能連到 AWS Public ECR，或檢查 DNS / proxy / firewall。
