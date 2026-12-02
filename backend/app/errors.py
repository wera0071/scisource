from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        self.status_code = status_code
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def install_handlers(app: FastAPI):
    @app.exception_handler(ApiError)
    async def api_error(request: Request, error: ApiError):
        return error_response(error.status_code, error.code, error.message)

    @app.exception_handler(RequestValidationError)
    async def validation(request: Request, error: RequestValidationError):
        return error_response(422, "invalid_request", "Проверьте параметры запроса.")

    @app.exception_handler(SQLAlchemyError)
    async def database(request: Request, error: SQLAlchemyError):
        return error_response(503, "database_unavailable", "База данных недоступна.")

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException):
        if error.detail == "upload_limit_exceeded":
            return error_response(413, "file_too_large", "Файл превышает допустимый размер.")
        return error_response(error.status_code, "http_error", str(error.detail))

    @app.exception_handler(Exception)
    async def internal(request: Request, error: Exception):
        return error_response(500, "internal_error", "Внутренняя ошибка сервиса.")
