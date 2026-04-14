import os
import requests
from typing import Optional, List, Dict, Any
from mcp.server.fastmcp import FastMCP

ROOT_PAGE_ID = "340f4477-db3d-8141-a2dd-ee51e57b0cf0"

mcp = FastMCP(
    "notion-lite",
    host="0.0.0.0",
    port=int(os.environ.get("PORT", "8000"))
)

NOTION_TOKEN = os.getenv("NOTION_TOKEN", "")
NOTION_VERSION = "2022-06-28"
BASE_URL = "https://api.notion.com/v1"

HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Notion-Version": NOTION_VERSION,
    "Content-Type": "application/json",
}


def ensure_token():
    if not NOTION_TOKEN:
        raise ValueError("NOTION_TOKEN is missing")


def notion_get(path: str, params: Optional[dict] = None) -> dict:
    r = requests.get(f"{BASE_URL}{path}", headers=HEADERS, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def notion_post(path: str, payload: dict) -> dict:
    r = requests.post(f"{BASE_URL}{path}", headers=HEADERS, json=payload, timeout=30)
    r.raise_for_status()
    return r.json()


def notion_patch(path: str, payload: dict) -> dict:
    r = requests.patch(f"{BASE_URL}{path}", headers=HEADERS, json=payload, timeout=30)
    r.raise_for_status()
    return r.json()


def notion_delete(path: str) -> None:
    r = requests.delete(f"{BASE_URL}{path}", headers=HEADERS, timeout=30)
    r.raise_for_status()


def extract_block_text(block: dict) -> str:
    block_type = block.get("type")
    if not block_type:
        return ""

    if block_type == "child_page":
        return block.get("child_page", {}).get("title", "")

    block_data = block.get(block_type, {})
    rich_text = block_data.get("rich_text", [])
    return "".join(rt.get("plain_text", "") for rt in rich_text)


def get_block_children(page_id: str, page_size: int = 100) -> List[dict]:
    data = notion_get(f"/blocks/{page_id}/children", params={"page_size": page_size})
    return data.get("results", [])


def list_child_pages_raw(page_id: str) -> List[dict]:
    children = get_block_children(page_id)
    result = []

    for block in children:
        if block.get("type") == "child_page":
            result.append({
                "page_id": block.get("id"),
                "title": block.get("child_page", {}).get("title", "")
            })

    return result


def find_page_recursive(title: str, current_page_id: str, depth: int = 0, max_depth: int = 5) -> Optional[dict]:
    if depth > max_depth:
        return None

    for child in list_child_pages_raw(current_page_id):
        if child["title"].strip() == title.strip():
            return child

    for child in list_child_pages_raw(current_page_id):
        found = find_page_recursive(title, child["page_id"], depth + 1, max_depth)
        if found:
            return found

    return None


def resolve_page(page_title_or_id: str) -> dict:
    value = page_title_or_id.strip()

    if len(value.replace("-", "")) == 32:
        return {"page_id": value, "title": value, "source": "id"}

    if value == "ROOT":
        return {"page_id": ROOT_PAGE_ID, "title": "ROOT", "source": "root"}

    found = find_page_recursive(value, ROOT_PAGE_ID)
    if not found:
        raise ValueError(f"Page not found under root: {value}")

    return {"page_id": found["page_id"], "title": found["title"], "source": "title"}


def get_page_blocks_brief(page_id: str, limit: int = 20) -> List[dict]:
    children = get_block_children(page_id)
    results = []

    for block in children:
        block_type = block.get("type")
        text = extract_block_text(block).strip()

        if block_type in ["paragraph", "bulleted_list_item", "numbered_list_item", "heading_1", "heading_2", "heading_3", "quote", "toggle", "to_do", "child_page"]:
            results.append({
                "idx": len(results) + 1,
                "block_id": block.get("id"),
                "type": block_type,
                "text": text
            })

        if len(results) >= limit:
            break

    return results


def update_block_text(block_id: str, text: str) -> None:
    block = notion_get(f"/blocks/{block_id}")
    block_type = block.get("type")

    supported_types = [
        "paragraph",
        "bulleted_list_item",
        "numbered_list_item",
        "heading_1",
        "heading_2",
        "heading_3",
        "to_do",
        "quote",
        "callout",
        "toggle"
    ]

    if block_type not in supported_types:
        raise ValueError(f"Unsupported block type: {block_type}")

    payload = {
        block_type: {
            "rich_text": [
                {
                    "type": "text",
                    "text": {"content": text}
                }
            ]
        }
    }

    if block_type == "to_do":
        payload["to_do"]["checked"] = block.get("to_do", {}).get("checked", False)

    if block_type == "callout":
        existing_callout = block.get("callout", {})
        if "icon" in existing_callout:
            payload["callout"]["icon"] = existing_callout["icon"]
        if "color" in existing_callout:
            payload["callout"]["color"] = existing_callout["color"]

    notion_patch(f"/blocks/{block_id}", payload)


def append_paragraph_to_page(page_id: str, text: str) -> None:
    payload = {
        "children": [
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [
                        {
                            "type": "text",
                            "text": {"content": text}
                        }
                    ]
                }
            }
        ]
    }
    notion_patch(f"/blocks/{page_id}/children", payload)


def is_descendant_of_root(page_id: str) -> bool:
    if page_id == ROOT_PAGE_ID:
        return True

    found = find_page_recursive_by_id(page_id, ROOT_PAGE_ID)
    return found is not None


def find_page_recursive_by_id(target_page_id: str, current_page_id: str, depth: int = 0, max_depth: int = 5) -> Optional[dict]:
    if depth > max_depth:
        return None

    for child in list_child_pages_raw(current_page_id):
        if child["page_id"] == target_page_id:
            return child

    for child in list_child_pages_raw(current_page_id):
        found = find_page_recursive_by_id(target_page_id, child["page_id"], depth + 1, max_depth)
        if found:
            return found

    return None


@mcp.tool()
def find_page_by_title(title: str) -> dict:
    ensure_token()
    found = find_page_recursive(title, ROOT_PAGE_ID)

    if not found:
        return {"ok": False, "message": "not found"}

    return {
        "ok": True,
        "page_id": found["page_id"],
        "title": found["title"]
    }


@mcp.tool()
def list_child_pages(page_title_or_id: str = "ROOT") -> dict:
    ensure_token()
    target = resolve_page(page_title_or_id)

    pages = list_child_pages_raw(target["page_id"])
    return {
        "ok": True,
        "count": len(pages),
        "pages": [{"title": p["title"], "page_id": p["page_id"]} for p in pages]
    }


@mcp.tool()
def read_page_brief(page_title_or_id: str, limit: int = 20) -> dict:
    ensure_token()
    target = resolve_page(page_title_or_id)

    blocks = get_page_blocks_brief(target["page_id"], limit=limit)
    return {
        "ok": True,
        "page_title": target["title"],
        "page_id": target["page_id"],
        "blocks": blocks
    }


@mcp.tool()
def append_text(page_title_or_id: str, text: str) -> dict:
    ensure_token()
    target = resolve_page(page_title_or_id)
    append_paragraph_to_page(target["page_id"], text)
    return {"ok": True}


@mcp.tool()
def replace_text(page_title_or_id: str, old_text: str, new_text: str) -> dict:
    ensure_token()
    target = resolve_page(page_title_or_id)
    blocks = get_page_blocks_brief(target["page_id"], limit=100)

    for block in blocks:
        if block["text"] == old_text:
            update_block_text(block["block_id"], new_text)
            return {"ok": True}

    return {"ok": False, "message": "text not found"}


@mcp.tool()
def delete_text(page_title_or_id: str, target_text: str) -> dict:
    ensure_token()
    target = resolve_page(page_title_or_id)
    blocks = get_page_blocks_brief(target["page_id"], limit=100)

    for block in blocks:
        if block["text"] == target_text:
            notion_delete(f"/blocks/{block['block_id']}")
            return {"ok": True}

    return {"ok": False, "message": "text not found"}


@mcp.tool()
def create_page(parent_page_title_or_id: str, new_page_title: str, content: str = "") -> dict:
    ensure_token()
    parent = resolve_page(parent_page_title_or_id)

    # 不允许同级重名
    siblings = list_child_pages_raw(parent["page_id"])
    for page in siblings:
        if page["title"].strip() == new_page_title.strip():
            return {"ok": False, "message": "duplicate page title"}

    payload = {
        "parent": {"type": "page_id", "page_id": parent["page_id"]},
        "properties": {
            "title": {
                "title": [
                    {
                        "type": "text",
                        "text": {"content": new_page_title}
                    }
                ]
            }
        }
    }

    new_page = notion_post("/pages", payload)
    new_page_id = new_page.get("id")

    if content.strip():
        append_paragraph_to_page(new_page_id, content)

    return {
        "ok": True,
        "page_id": new_page_id,
        "title": new_page_title
    }


if __name__ == "__main__":
    mcp.run(transport="sse")