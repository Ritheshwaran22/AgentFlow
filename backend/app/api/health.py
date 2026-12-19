from fastapi import APIRouter, Response

from app.db.session import check_database_connectivity

router = APIRouter(tags=["health"])


@router.get("/health", summary="Check API and database health")
def health_check(response: Response) -> dict[str, str]:
    db_ok, db_error = check_database_connectivity()
    if not db_ok:
        response.status_code = 503
        return {
            "status": "degraded",
            "service": "agentcore-api",
            "database": db_error or "unavailable",
        }
    return {"status": "ok", "service": "agentcore-api"}
