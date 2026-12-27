"""Turn a TMS NDR record into an Ndr row (insert or update; never duplicated)."""
from django.utils.dateparse import parse_datetime

from .models import Ndr, record


def upsert_ndr(account, data):
    customer, fields = data.get("customer") or {}, {
        "awb": data["awb"],
        "brand": data.get("brand", ""),
        "reason_code": data["reason_code"],
        "courier_remark": data.get("courier_remark", ""),
        "attempt_no": data.get("attempt_no") or 1,
        "attempted_at": parse_datetime(data["attempted_at"]),
        "payment_mode": data.get("payment_mode", ""),
        "cod_amount": data.get("cod_amount") or 0,
        "address": data.get("address") or {},
        "items": data.get("items") or [],
        "raw": data,
    }
    fields.update(customer_name=customer.get("name", ""), phone=customer.get("phone", ""),
                  preferred_language=customer.get("preferred_language"))
    ndr, created = Ndr.objects.update_or_create(account=account, ndr_id=data["ndr_id"], defaults=fields)
    if created:
        record(ndr, "ndr_ingested", reason_code=ndr.reason_code, attempt_no=ndr.attempt_no)
    return ndr, created
