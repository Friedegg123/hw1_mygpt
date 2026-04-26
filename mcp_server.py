# -*- coding: utf-8 -*-
import os
from pathlib import Path

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("hw1-mcp-server")
BASE_DIR = Path("/home/xinya/生成式AI/生成式HW1").resolve()


def _resolve_safe_path(path_value: str) -> Path:
    target = (BASE_DIR / path_value).resolve()
    if not str(target).startswith(str(BASE_DIR)):
        raise PermissionError(f"Access denied: {path_value}")
    return target


@mcp.tool(description="Read file content inside workspace")
def read_file(file_path: str) -> str:
    target = _resolve_safe_path(file_path)
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"File not found: {file_path}")
    return target.read_text(encoding="utf-8", errors="ignore")


@mcp.tool(description="List directory entries inside workspace")
def list_directory(directory_path: str = ".") -> list[str]:
    target = _resolve_safe_path(directory_path)
    if not target.exists() or not target.is_dir():
        raise NotADirectoryError(f"Not a directory: {directory_path}")
    return [item.name for item in sorted(target.iterdir())]


@mcp.tool(description="Fetch HTTP or HTTPS URL content")
def fetch_url(url: str, timeout_seconds: int = 10) -> str:
    if not url.startswith(("http://", "https://")):
        raise ValueError("Only HTTP/HTTPS URLs are allowed")
    timeout = max(1, min(timeout_seconds, 30))
    with httpx.Client(timeout=timeout) as client:
        response = client.get(url, follow_redirects=True)
        response.raise_for_status()
        return response.text[:5000]


@mcp.tool(description="Write text file inside workspace")
def write_file(file_path: str, content: str) -> str:
    target = _resolve_safe_path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"File written successfully: {file_path}"


if __name__ == "__main__":
    os.chdir(BASE_DIR)
    mcp.run(transport="stdio")
