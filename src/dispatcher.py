import json
import os
import urllib.request
import urllib.error
import boto3
from botocore.exceptions import ClientError

SECRET_NAME = os.environ.get("SECRET_NAME", "smart-factory/alert-webhook")
secrets_client = boto3.client("secretsmanager")
_cached_webhook_url = None


def get_webhook_url() -> str:
    global _cached_webhook_url
    if _cached_webhook_url:
        return _cached_webhook_url

    try:
        response = secrets_client.get_secret_value(SecretId=SECRET_NAME)
        secret_dict = json.loads(response["SecretString"])
        _cached_webhook_url = secret_dict["WEBHOOK_URL"]
        return _cached_webhook_url
    except ClientError as exc:
        print(f"Secrets Manager error: {exc}")
        raise


def lambda_handler(event, context):
    # Unwrap SNS -> EventBridge -> detail payload
    sns_message = event["Records"][0]["Sns"]["Message"]
    eb_event = json.loads(sns_message) if isinstance(sns_message, str) else sns_message
    detail = eb_event.get("detail", eb_event)

    ticket_payload = {
        "machine_id": detail.get("machine_id", "UNKNOWN-ASSET"),
        "severity": detail.get("severity", "HIGH"),
        "fault_code": detail.get("fault_code", "THRESHOLD_BREACH"),
        "temperature_c": detail.get("temperature_c", 0.0),
        "timestamp": eb_event.get("time", ""),
        "source": eb_event.get("source", "smartfactory.telemetry"),
        "detail_type": eb_event.get("detail-type", "MachineThresholdBreach"),
    }

    webhook_url = get_webhook_url()
    req = urllib.request.Request(
        webhook_url,
        data=json.dumps(ticket_payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "SmartFactory-EventDispatcher/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp_text = resp.read().decode("utf-8")
            print(f"Maintenance ticket dispatched ({resp.getcode()}): {resp_text}")
            return {"statusCode": resp.getcode(), "body": resp_text}
    except urllib.error.HTTPError as err:
        print(f"Webhook HTTP error {err.code}: {err.read().decode('utf-8')}")
        raise
