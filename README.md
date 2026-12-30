# 02-iiot-event-dispatcher

![AWS](https://img.shields.io/badge/AWS-Event--Driven%20IIoT-232F3E?logo=amazonaws&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.x-3776AB?logo=python&logoColor=white)
![IaC](https://img.shields.io/badge/IaC-AWS%20SAM-FF9900?logo=amazonwebservices&logoColor=white)
![CI/CD](https://img.shields.io/badge/CI%2FCD-GitHub%20Actions%20OIDC-2088FF?logo=githubactions&logoColor=white)

> **Part 2 of 3** in the **Smart Factory Predictive Maintenance Platform** — an event-driven **Industrial IoT (IIoT) fault-dispatching pipeline** built with AWS SAM, Amazon EventBridge, SNS, SQS, AWS Lambda, Secrets Manager, and GitHub Actions OIDC CI/CD. Simulates a smart-factory telemetry stream where machine threshold breaches are filtered by severity, buffered against delivery failures with a Dead-Letter Queue (DLQ), and routed in real time to plant maintenance channels via **Make.com** (`CRITICAL` to Telegram, `HIGH` to Email, and `LOW` noise dropped at the event bus).

---

## Architecture Overview

```text
Telemetry Producer (PLC / Edge / CLI)
            │
            ▼
Amazon EventBridge (SmartFactoryBus)
   ├── [LOW severity] ──────────────────► Dropped at bus (noise reduction)
   ├── [Delivery failure] ──────────────► Amazon SQS DLQ (smart-factory-eventbridge-dlq, 14-day retention)
   └── [CRITICAL / HIGH] ───────────────► Amazon SNS (smart-factory-fault-alerts)
                                                  │
                                                  ▼
                                         AWS Lambda (FaultAlertDispatcherFunction)
                                           ├── Fetches webhook from AWS Secrets Manager
                                           └── POSTs JSON payload to Make.com Router
                                                  ├── CRITICAL ─► Telegram Alert + Google Sheet Log
                                                  └── HIGH ─────► Email Alert + Google Sheet Log
```

---

## Smart Factory Series

| Part | Repository | Role in Platform | Status |
| :--- | :--- | :--- | :--- |
| **Part 1** | [`01-cloud-portfolio-api`](https://github.com/TMcLane94/01-cloud-portfolio-api) | Serverless ingestion API, DynamoDB state store (`PlantAssetStatus`), and live CloudFront dashboard | Complete |
| **Part 2** | **`02-iiot-event-dispatcher`** *(this repo)* | EventBridge (`SmartFactoryBus`), SNS, SQS DLQ fault handling, and tiered alerting | Complete |
| **Part 3** | `03-bedrock-predictive-maintenance` | AWS IoT Core MQTT ingestion, anomaly detection, and Amazon Bedrock AI triage | In Progress |

---

## Key Features

* **Infrastructure as Code (IaC)** — Entire serverless stack defined in `template.yaml` and deployed with **AWS SAM**:
  * `SmartFactoryBus` (`AWS::Events::EventBus`)
  * `EventBridgeDispatchDLQ` (`AWS::SQS::Queue` → `smart-factory-eventbridge-dlq`, `1209600`s / 14-day retention)
  * `PlantFaultAlertsTopic` (`AWS::SNS::Topic` → `smart-factory-fault-alerts`)
  * `FaultAlertDispatcherFunction` (Lambda webhook dispatcher)
* **Resiliency & Noise Filtering** — EventBridge rules drop `LOW` severity noise before compute is invoked; undelivered events fall back to `smart-factory-eventbridge-dlq` for up to 14 days.
* **Zero Hardcoded Secrets** — Make.com webhook URLs live exclusively in **AWS Secrets Manager** (`smart-factory/alert-webhook`) and are fetched at runtime by Lambda.
* **Keyless CI/CD (OIDC)** — `.github/workflows/deploy.yml` authenticates to AWS via **GitHub Actions OIDC** (`GitHubActions-SmartFactory-DeployRole`) using exact `sub` claim matching—no long-lived AWS access keys stored in GitHub.
* **Least-Privilege IAM** — Deployment role is scoped to `us-east-1`, the SAM artifact bucket, the `Serverless-2016-10-31` transform, and the stack's truncated IAM execution role prefix (`smart-factory-event-dispa*`).

---

## Severity Routing Logic

| Severity | EventBridge Filter | Action | Destination |
| :--- | :--- | :--- | :--- |
| **`CRITICAL`** | Matched | Fan-out via `smart-factory-fault-alerts` → Lambda → Make.com | Telegram instant alert + Google Sheet log |
| **`HIGH`** | Matched | Fan-out via `smart-factory-fault-alerts` → Lambda → Make.com | Email alert + Google Sheet log |
| **`LOW`** | Ignored | Dropped at `SmartFactoryBus` | None (no Lambda invocation / cost) |

---

## Tech Stack

| Layer | Services & Tools |
| :--- | :--- |
| **Event Bus & Messaging** | Amazon EventBridge (`SmartFactoryBus`), Amazon SNS (`smart-factory-fault-alerts`), Amazon SQS DLQ (`smart-factory-eventbridge-dlq`) |
| **Compute & Secrets** | AWS Lambda (`FaultAlertDispatcherFunction`), AWS Secrets Manager (`smart-factory/alert-webhook`) |
| **Automation & Alerting** | Make.com Router, Telegram, Email, Google Sheets |
| **IaC & CI/CD** | AWS SAM / CloudFormation, GitHub Actions (OIDC) |

---

## Verification Commands

Test all three severity branches against `SmartFactoryBus` in `us-east-1`:

```bash
# CRITICAL severity (triggers Telegram instant alert + Sheet log)
aws events put-events --entries '[{"EventBusName":"SmartFactoryBus","Source":"smartfactory.telemetry","DetailType":"MachineThresholdBreach","Detail":"{\"machine_id\":\"CNC-LINE-04\",\"severity\":\"CRITICAL\",\"fault_code\":\"OVERHEAT_SHUTDOWN\",\"temperature_c\":96.5}"}]'

# HIGH severity (triggers Email alert + Sheet log)
aws events put-events --entries '[{"EventBusName":"SmartFactoryBus","Source":"smartfactory.telemetry","DetailType":"MachineThresholdBreach","Detail":"{\"machine_id\":\"CNC-LINE-04\",\"severity\":\"HIGH\",\"fault_code\":\"BEARING_WEAR_WARN\",\"temperature_c\":76.5}"}]'

# LOW severity (dropped by EventBridge)
aws events put-events --entries '[{"EventBusName":"SmartFactoryBus","Source":"smartfactory.telemetry","DetailType":"MachineThresholdBreach","Detail":"{\"machine_id\":\"CNC-LINE-04\",\"severity\":\"LOW\",\"fault_code\":\"MINOR_VIBRATION\",\"temperature_c\":45.0}"}]'

# Verify SQS Dead-Letter Queue is empty
DLQ_URL=$(aws sqs get-queue-url --queue-name smart-factory-eventbridge-dlq --query QueueUrl --output text)
aws sqs get-queue-attributes --queue-url "$DLQ_URL" --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible
```

---

## Deployment

Every push to `main` triggers `.github/workflows/deploy.yml`:

1. Exchanges GitHub OIDC JWT for temporary AWS credentials (`sts:AssumeRoleWithWebIdentity`).
2. Runs `sam build --use-container`.
3. Runs `sam deploy --resolve-s3 --no-confirm-changeset --no-fail-on-empty-changeset`.

> Keep `samconfig.toml` and `.aws-sam/` listed in `.gitignore` so deployment-specific account details are never pushed to GitHub.

---

## Security Hygiene

* Make.com webhook URLs are stored exclusively in AWS Secrets Manager (`smart-factory/alert-webhook`) and fetched at runtime.
* Automated CI/CD deploys using short-lived credentials via GitHub Actions OIDC (`GitHubActions-SmartFactory-DeployRole`).
* Deployment IAM permissions are scoped to `us-east-1` and the stack's specific resource prefixes.

---

## Author

**Tevin McLane** — Maintenance Engineering Technician transitioning into AWS Cloud & IIoT Engineering  
GitHub: [@TMcLane94](https://github.com/TMcLane94)
