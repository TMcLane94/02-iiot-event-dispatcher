# 02-iiot-event-dispatcher

Event-driven **Industrial IoT (IIoT) fault-dispatching pipeline** built with **AWS SAM**, **Amazon EventBridge**, **SNS**, **SQS**, **AWS Lambda**, **Secrets Manager**, and **GitHub Actions OIDC CI/CD**.

Simulates a smart-factory telemetry stream where machine threshold breaches are filtered by severity, buffered against delivery failures with a Dead-Letter Queue (DLQ), and routed in real time to plant maintenance channels via **Make.com** (Telegram for `CRITICAL`, Email for `HIGH`, and `LOW` noise dropped at the event bus).

---

## Architecture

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

## Key Engineering Highlights

- **Infrastructure as Code (IaC):** Entire serverless stack defined in `template.yaml` and deployed with **AWS SAM**:
  - `SmartFactoryBus` (`AWS::Events::EventBus`)
  - `EventBridgeDispatchDLQ` (`AWS::SQS::Queue` → `smart-factory-eventbridge-dlq`, `1209600`s / 14-day retention)
  - `PlantFaultAlertsTopic` (`AWS::SNS::Topic` → `smart-factory-fault-alerts`)
  - `FaultAlertDispatcherFunction` (Lambda webhook dispatcher)
- **Resiliency & Noise Filtering:** EventBridge rules drop `LOW` severity noise before compute is invoked; undelivered events fall back to `smart-factory-eventbridge-dlq` for up to 14 days.
- **Zero Hardcoded Secrets:** Make.com webhook URLs live exclusively in **AWS Secrets Manager** (`smart-factory/alert-webhook`) and are fetched at runtime by Lambda.
- **Keyless CI/CD (OIDC):** `.github/workflows/deploy.yml` authenticates to AWS via **GitHub Actions OIDC** (`GitHubActions-SmartFactory-DeployRole`) using exact `sub` claim matching—no long-lived AWS access keys stored in GitHub.
- **Least-Privilege IAM:** Deployment role is scoped to `us-east-1`, the SAM artifact bucket, the `Serverless-2016-10-31` transform, and the stack's truncated IAM execution role prefix (`smart-factory-event-dispa*`).

## Severity Routing Logic

| Severity | EventBridge Filter | Action | Destination |
| :--- | :--- | :--- | :--- |
| **`CRITICAL`** | Matched | Fan-out via `smart-factory-fault-alerts` → Lambda → Make.com | Telegram instant alert + Google Sheet log |
| **`HIGH`** | Matched | Fan-out via `smart-factory-fault-alerts` → Lambda → Make.com | Email alert + Google Sheet log |
| **`LOW`** | Ignored | Dropped at `SmartFactoryBus` | None (no Lambda invocation / cost) |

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

## CI/CD Pipeline

Every push to `main` triggers `.github/workflows/deploy.yml`:
1. Exchanges GitHub OIDC JWT for temporary AWS credentials (`sts:AssumeRoleWithWebIdentity`).
2. Runs `sam build --use-container`.
3. Runs `sam deploy --resolve-s3 --no-confirm-changeset --no-fail-on-empty-changeset`.

## Part of the Smart Factory Predictive Maintenance Platform

1. `01-cloud-portfolio-api` — Serverless API & asset status portfolio
2. **`02-iiot-event-dispatcher`** — Event-driven IIoT fault routing & OIDC CI/CD *(this repo)*
3. `03-bedrock-predictive-maintenance` — IoT Core, S3 telemetry, anomaly detection & Amazon Bedrock triage *(next)*
