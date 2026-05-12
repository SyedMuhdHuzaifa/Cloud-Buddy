"""
Automation router — all /automate/* endpoints.
Implements the preview → confirm → rollback pattern for AWS resource actions.
"""

from uuid import UUID

from botocore.exceptions import ClientError
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from automation_config import get_sts_client
from automation_database import get_db
from automation_models import AutomationLog
from automation_schemas import ActionPayload, ActionResult, LogEntry, PreviewResponse
from services import executor, preflight, rollback

router = APIRouter(prefix="/automate", tags=["automation"])


@router.get("/health/credentials")
async def check_credentials():
    """Verify AWS credentials are valid by calling STS GetCallerIdentity."""
    try:
        sts = get_sts_client()
        identity = sts.get_caller_identity()
        return {
            "status": "valid",
            "account": identity.get("Account"),
            "arn": identity.get("Arn"),
            "user_id": identity.get("UserId"),
        }
    except ClientError as exc:
        error_message = exc.response.get("Error", {}).get("Message", "Invalid AWS credentials")
        raise HTTPException(status_code=401, detail=error_message)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


def _build_preview_message(payload: ActionPayload, before_state: dict) -> str:
    estimated = (
        f" Estimated saving: ${payload.estimated_saving_usd:.2f}/month."
        if payload.estimated_saving_usd is not None
        else ""
    )
    target_region = payload.params.get("target_region")
    delete_old_resource = payload.params.get("delete_old_resource", False)
    migration_note = (
        f" It will be migrated from '{payload.region}' to '{target_region}'"
        f" and the source resource will {'be deleted' if delete_old_resource else 'remain'} after the target is ready."
        if target_region
        else ""
    )
    return (
        f"This will run action '{payload.action}' on resource '{payload.resource_id}' in region '{payload.region}'."
        f" Current state snapshot: {before_state}.{migration_note}{estimated}"
    )


@router.post("/trigger", response_model=PreviewResponse)
async def trigger_action(payload: ActionPayload, db: AsyncSession = Depends(get_db)):
    passed, warnings, before_state = await preflight.check(payload)

    log_row = AutomationLog(
        action=payload.action,
        resource_id=payload.resource_id,
        region=payload.region,
        reason=payload.reason,
        estimated_saving_usd=payload.estimated_saving_usd,
        params=payload.params,
        before_state=before_state,
        status="pending" if passed else "failed",
    )

    db.add(log_row)
    await db.commit()
    await db.refresh(log_row)

    if not passed:
        log_row.error_message = "; ".join(warnings)
        await db.commit()
        raise HTTPException(status_code=400, detail=warnings)

    return PreviewResponse(
        log_id=str(log_row.id),
        action=log_row.action,
        resource_id=log_row.resource_id,
        region=log_row.region,
        preview_message=_build_preview_message(payload, before_state),
        before_state=before_state,
        estimated_saving_usd=float(log_row.estimated_saving_usd) if log_row.estimated_saving_usd is not None else None,
        preflight_passed=True,
        preflight_warnings=warnings,
    )


@router.post("/confirm/{log_id}", response_model=ActionResult)
async def confirm_action(log_id: UUID, db: AsyncSession = Depends(get_db)):
    row = await db.get(AutomationLog, str(log_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Log entry not found")

    if row.status != "pending":
        raise HTTPException(status_code=400, detail=f"Action cannot be confirmed from status '{row.status}'")

    success, after_state, error = await executor.run(row)
    row.after_state = after_state if success else None
    row.status = "success" if success else "failed"
    row.error_message = None if success else error

    await db.commit()

    return ActionResult(
        log_id=str(row.id),
        status=row.status,
        message="Action executed successfully" if success else f"Action execution failed: {error}",
        after_state=row.after_state,
    )


@router.post("/rollback/{log_id}")
async def rollback_action(log_id: UUID, db: AsyncSession = Depends(get_db)):
    row = await db.get(AutomationLog, str(log_id))
    if row is None:
        raise HTTPException(status_code=404, detail="Log entry not found")

    if row.status != "success":
        raise HTTPException(status_code=400, detail="Only successful actions can be rolled back")

    ok, message = await rollback.run(row)
    if not ok:
        raise HTTPException(status_code=400, detail=message)

    row.status = "rolled_back"
    await db.commit()

    return {"log_id": str(row.id), "message": message}


@router.get("/log", response_model=list[LogEntry])
async def get_log(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    query = select(AutomationLog).order_by(AutomationLog.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(query)
    rows = result.scalars().all()

    return [
        LogEntry(
            id=str(row.id),
            created_at=row.created_at,
            action=row.action,
            resource_id=row.resource_id,
            region=row.region,
            reason=row.reason,
            estimated_saving_usd=float(row.estimated_saving_usd) if row.estimated_saving_usd is not None else None,
            params=row.params or {},
            before_state=row.before_state or {},
            after_state=row.after_state,
            status=row.status,
            error_message=row.error_message,
        )
        for row in rows
    ]
