import os
import requests
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("notion-lite", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")))

NOTION_TOKEN = os.getenv("NOTION_TOKEN", "")
NOTION_VERSION = "2022-06-28"

headers = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Notion-Version": NOTION_VERSION,
    "Content-Type": "application/json",
}


def ensure_token():
    if not NOTION_TOKEN:
        raise ValueError("NOTION_TOKEN is missing")


@mcp.tool()
def read_page(page_id: str) -> dict:
    ensure_token()
    url = f"https://api.notion.com/v1/blocks/{page_id}/children?page_size=100"
    r = requests.get(url, headers=headers)
    r.raise_for_status()

    data = r.json()
    results = []

    for block in data.get("results", []):
        block_type = block.get("type")
        text_value = ""

        if block_type in block and "rich_text" in block[block_type]:
            text_value = "".join(
                rt.get("plain_text", "") for rt in block[block_type]["rich_text"]
            )

        results.append({
            "block_id": block.get("id"),
            "type": block_type,
            "text": text_value
        })

    return {"results": results}


@mcp.tool()
def update_block(block_id: str, text: str) -> dict:
    ensure_token()

    get_url = f"https://api.notion.com/v1/blocks/{block_id}"
    get_r = requests.get(get_url, headers=headers)
    get_r.raise_for_status()

    block = get_r.json()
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
        checked = block.get("to_do", {}).get("checked", False)
        payload["to_do"]["checked"] = checked

    if block_type == "callout":
        existing_callout = block.get("callout", {})
        if "icon" in existing_callout:
            payload["callout"]["icon"] = existing_callout["icon"]
        if "color" in existing_callout:
            payload["callout"]["color"] = existing_callout["color"]

    patch_url = f"https://api.notion.com/v1/blocks/{block_id}"
    r = requests.patch(patch_url, headers=headers, json=payload)
    r.raise_for_status()

    return {"ok": True, "data": r.json()}


@mcp.tool()
def delete_block(block_id: str) -> dict:
    ensure_token()
    url = f"https://api.notion.com/v1/blocks/{block_id}"
    r = requests.delete(url, headers=headers)
    r.raise_for_status()
    return {"ok": True}


@mcp.tool()
def append_paragraph(page_id: str, text: str) -> dict:
    ensure_token()
    url = f"https://api.notion.com/v1/blocks/{page_id}/children"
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

    r = requests.patch(url, headers=headers, json=payload)
    r.raise_for_status()
    return {"ok": True, "data": r.json()}


if __name__ == "__main__":
    mcp.run(transport="sse")