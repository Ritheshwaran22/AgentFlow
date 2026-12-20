from fastapi import APIRouter, Request, Response

from app.db.session import check_database_connectivity

router = APIRouter(tags=["health"])


@router.get("/health", summary="Check API and database health")
def health_check(request: Request, response: Response) -> dict[str, str]:
    security_error = getattr(request.app.state, "security_config_error", None)
    if security_error:
        response.status_code = 503
        return {
            "status": "degraded",
            "service": "agentcore-api",
            "database": "unavailable",
            "detail": security_error,
        }

    db_ok, db_error = check_database_connectivity()
    if not db_ok:
        response.status_code = 503
        return {
            "status": "degraded",
            "service": "agentcore-api",
            "database": db_error or "unavailable",
        }

    startup_error = getattr(request.app.state, "startup_error", None)
    if startup_error:
        response.status_code = 503
        return {
            "status": "degraded",
            "service": "agentcore-api",
            "database": f"Startup initialization failed ({startup_error}).",
        }

    return {"status": "ok", "service": "agentcore-api"}
