# Sample API

> 后端基础路径：`/api/v1`
> 鉴权：除特殊说明外均走 JWT，需带 `Authorization: Bearer <token>`

## 1. 角色

### 1.1 最近聊过的单角色

`POST /api/v1/user/character/recently_chatted_single`

**Request**

```json
{ "limit": 1 } // 可选，默认 1
```

**Response.data**

```json
{
  "character_id": "12345",
  "character_name": "Alice",
  "avatar_url": "https://example.com/avatar.png"
}
```

### 1.2 同步生成拍立得

`POST /api/v1/chat/polaroid/generate`

**Request**

```json
{
  "character_id": "12345",          // 必填
  "conversation_id": "67890"        // 可选
}
```

**Response.data**

```json
{
  "polaroid_id": "111",
  "image_url": "https://example.com/polaroid.png",
  "watermark_url": "https://example.com/polaroid_wm.png",
  "is_free": true,
  "remaining_free_count": 2,
  "relationship_delta": 0
}
```

### 1.3 角色榜

`POST /api/v1/activity/one_last_dance/leaderboard/character`

**鉴权：免登录可访问**

**Request**

```json
{ "gender": "male" }
```

**Response.data**

```json
{
  "date": "2026-05-04",
  "items": []
}
```

- `gender` 不合法时返回 `code=3`。
