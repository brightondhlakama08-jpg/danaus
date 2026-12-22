# AFINA API: sign-in, hosted stories, plans and partner reporting

This is the contract the Danaus plugin is written to. The server doesn't exist yet. The plugin
is tested against a local stand-in, `tests/fake_afina.py`, which follows this document.

The server decides who may do what. The plugin holds no licence check: it shows what the server
returns, and shows the server's own message when something isn't allowed.

## Basics

- Base address: the `afina_api_url` setting (`[AFINA API URL]` until there is one). Paths below
  start with `/api`.
- HTTPS only. The plugin refuses any other address except this computer's own, for testing.
- JSON in UTF-8, except where a path says otherwise. Times are ISO 8601 in UTC.
- Signed-in requests carry `Authorization: Bearer <token>`.
- The plugin does not pass the token on when the server redirects. Avoid redirects.
- Unknown keys must be ignored on both sides, so either can add to this later.

### Errors

Any status of 400 or above returns:

```json
{"error": {"code": "deadline_passed", "message": "This report closed on 31 March.",
           "fields": [{"id": "wells_repaired", "message": "Use a whole number."}]}}
```

`message` is a plain sentence in the user's language, and is shown as it is. `fields` is optional.

| Status | Meaning | What the plugin does |
|---|---|---|
| 401 | The token is missing, wrong or expired | Forgets the token and asks the user to sign in |
| 402 | Needs a different plan | Shows one upgrade message (see [Plans](#plans)) |
| 403 | Signed in, but not allowed (role) | Shows `message` |
| 404 | Doesn't exist, or isn't yours | Shows `message` or a general sentence |
| 409 | Changed since it was opened, or already approved | Shows `message` and offers to refresh |
| 413 | Too large | Says so |
| 422 | Something needs changing | Shows `message` and each of `fields` |
| 429 | Too many requests; `Retry-After` in seconds | Says how long to wait |
| 5xx | The server's fault | Says to try later. Nothing is lost |

## Signing in

A one-time code by email. There are no passwords.

`POST /api/auth/code` with `{"email": "..."}` returns 202 and `{}`, whether or not there is an
account, so nobody can find out who has one. Codes work once and expire after 10 minutes.

`POST /api/auth/token` with `{"email": "...", "code": "123456"}` returns
`{"token": "...", "expires_at": "..."}`, or 422 if the code is wrong or old. Limit attempts.

`POST /api/auth/sign-out` ends the token. Returns 200 and `{}`.

The plugin keeps the token in the QGIS Authentication Manager, and doesn't store the email.

`GET /api/me`:

```json
{"name": "...", "email": "...", "plan": "free",
 "trial": {"plan": "pro", "ends_at": "2027-01-05T00:00:00Z"},
 "credits": 5, "stories": {"online": 1, "limit": 1},
 "organisations": [{"id": "org_1", "name": "Hope Wells", "role": "partner"}]}
```

- `plan`: `free`, `story_pass`, `pro`, `organisation`, `partner_reporting` or `enterprise`.
- `trial`: the 14 days of Pro every new account gets, or `null`. When it ends the account goes back
  to `plan` and keeps what it made.
- `credits`, and `stories.limit`, may be `null` when they don't apply.

The plugin only shows this, in **Your account**. It decides nothing from it.

## Plans

The plugin never works out for itself whether something is allowed. It asks for the thing, and the
server does it or answers 402:

```json
{"error": {"code": "plan_required", "feature": "no_badge", "message": "This needs a paid plan.",
           "plans": ["story_pass", "pro", "organisation"]}}
```

The plugin then shows one message saying what the feature is, which `plans` have it, and that work
on this computer is unaffected, with a **See plans** button. It never appears in any other way.

| `feature` | When |
|---|---|
| `no_badge` | Publishing online without "Made with Danaus" |
| `password` | Publishing online with a password |
| `voice_over` | Making an AI voice-over |
| `premium_theme` | Adding a premium theme, or publishing online with one |
| `editors`, `partners` | Inviting an editor or a partner |
| `donor_pdf`, `data_export` | A lead exporting a programme |
| `statistics` | Opening reader statistics |

`GET /pricing` (no `/api`, no token) sends the browser on to the pricing page. **See plans** opens
it, so the page can move without a plugin update.

Always free, and never sent to the server: every layout, the four bundled themes, the theme
builder, recorded narration, AI text with the user's own Anthropic key, and saving a web page, zip
or PDF.

### Pages on the website

`POST /api/links` with `{"to": "...", "story": "<id>"}` or `{"to": "...", "template": "<id>"}`
returns `{"url": "https://..."}`: a page the user is already signed in to. `to` is `statistics` or
`editors` (for a story), or `partners`, `donor_pdf` or `data_export` (for a template). The link must
work once and stop working soon after. The server checks that the story or template is theirs.

## Hosted stories

Sent only when the user presses **Publish** or **Update it**.

`GET /api/stories/{id}` returns the user's story as below, or 404 when it isn't online:

```json
{"id": "...", "online": true, "url": "https://...", "version": 2, "badge": true,
 "password_set": false, "published_at": "2026-12-22T08:00:00Z"}
```

`id` is the story's own id, made by the plugin. An id that belongs to another account is a 404 here
and a 409 on publish.

`POST /api/stories/check` asks first, before the plugin builds anything:
`{"id": "...", "badge": false, "password": true, "theme": "afina-classic", "replaces_version": 2}`.
`password` here says only whether there is one. Returns `{"max_bytes": 26214400}`, or an error.

`POST /api/stories`, with an `Idempotency-Key` as for reports:

```json
{
  "id": "...",
  "replaces_version": null,
  "badge": true,
  "password": {"mode": "set", "value": "..."},
  "story": {},
  "theme_css": "..."
}
```

- `story` is a whole story in the story format, with every file inline.
- `password.mode` is `none`, `keep` (the one it has) or `set`. Store only a slow hash, limit
  attempts, and don't log it.
- `replaces_version` is the version the user was looking at, or `null`. If there is a newer one,
  return 409.
- Returns 201 and the record above. An update keeps the same `url`.

`POST /api/stories/{id}/unpublish` with `{}` takes it offline. Returns 200 and `{}`.

The server must check everything again: the story against the schema, sizes, HTML in text (allow
only what the story format allows), file types, and `theme_css` (custom properties, font faces with
inline data and mood rules only; no other addresses). The badge comes from the account, not from
`story.badge`. For rejected content return 422, with a chapter's id in `fields` where one is to
blame.

Never sent: private notes, unaccepted AI drafts, the project file, file paths, layers that aren't on
a chapter's map, or a photo marked `no` for consent.

## Premium themes

`GET /api/themes` returns `{"themes": [{"id": "fireside", "name": "Fireside", "version": "1.0.0",
"description": "..."}]}`.

`GET /api/themes/{id}/package` returns `{"package": "<base64>", "sha256": "..."}`: a
`.danaus-theme` file. The plugin checks it like any theme file before installing it. It may not use
the id of a bundled theme.

## AI voice-over

`POST /api/voice-overs` with `{"text": "...", "language": "en"}` returns
`{"mime": "audio/mpeg", "audio": "<base64>"}`. `mime` may also be `audio/mp4`, `audio/ogg` or
`audio/wav`. Return 422 for a language without a good voice. The text is what the user wrote for the
narrator, shown to them before it goes. Don't keep it.

## Partner reporting

A **lead** organisation publishes a template. Each **partner** submits one chapter for it. The
lead reviews, comments, and compiles the approved chapters into one programme story.

### List

`GET /api/reporting/templates`:

```json
{"templates": [{
  "id": "tpl_1", "title": "Quarter 1 report", "programme": "Rukato water programme",
  "lead": "Clean Water Trust", "due_at": "2026-04-15",
  "role": "partner", "status": "changes_requested", "story_ready": false
}]}
```

- `role`: `partner` or `lead`, for the signed-in user.
- `status`: `not_started`, `submitted`, `changes_requested` or `approved`. For partners only.
- `story_ready`: true when a lead can open the compiled story.

### One template

`GET /api/reporting/templates/{id}` returns the list entry, plus:

```json
{
  "version": 3,
  "instructions": "Say what changed this quarter, and what comes next.",
  "chapter": {"title": "Our ward this quarter", "hint": "...", "photo_required": true,
              "max_words": 400},
  "fields": [
    {"id": "wells_repaired", "label": "Water points repaired", "type": "number",
     "required": true, "help": "Since 1 January"},
    {"id": "ward", "label": "Ward", "type": "choice", "required": true,
     "options": ["Ward 1", "Ward 2"]}
  ],
  "layers": [
    {"id": "points", "label": "Water points", "geometry": "point", "required": true,
     "columns": ["wp_name", "status"]}
  ],
  "max_bytes": 26214400,
  "submission": {
    "id": "sub_9", "version": 1, "status": "changes_requested", "submitted_at": "...",
    "values": {"wells_repaired": 4},
    "comments": [{"id": "c1", "author": "T. Moyo", "body": "Which month?", "created_at": "...",
                  "about": "wells_repaired"}]
  }
}
```

- Field `type`: `text`, `long_text`, `number`, `date` (`YYYY-MM-DD`) or `choice`.
- `geometry`: `point`, `line`, `polygon` or `any`.
- `about` is a field id, a layer id, `chapter`, or empty for the whole report.
- `submission` is `null` before the first submission.

### Submit

`POST /api/reporting/templates/{id}/submissions` sends the first version, and every later one.
Sent only when the user presses **Submit**, after a screen that lists what is in it.

```json
{
  "template_version": 3,
  "replaces_version": 1,
  "chapter": {},
  "assets": [],
  "values": {"wells_repaired": 4, "ward": "Ward 2"},
  "layers": [{"id": "points", "name": "water_points", "feature_count": 12, "geojson": {}}]
}
```

- `chapter` and `assets` are a chapter and its files in the story format
  (`schemas/danaus-story-v1.json`), with the map as a picture and files inline.
- `layers[].geojson` is a FeatureCollection in longitude and latitude. It has **only** the
  columns the template asks for.
- `replaces_version` is the version the user was looking at, or `null`. If there is a newer one,
  return 409.
- `Idempotency-Key`: a random id for this version. If a request arrives again with the same key,
  return the first answer. The plugin sends the same key when the user retries after a
  connection problem.

Returns 201 and the new `submission` object. Its `status` is `submitted`.

Never sent: the user's story as a whole, private notes, AI drafts that weren't accepted, sound,
other layers, other columns, file paths, or a photo marked `no` for consent.

The server must check all of this again: field types, required items, sizes, geometry, and HTML in
the chapter body (allow only what the story format allows).

### The programme story

`GET /api/reporting/templates/{id}/story`, for leads, returns
`{"url": "https://...", "expires_at": "..."}`. The link opens in the browser, so it must work
without the token and stop working soon after. 404 until there is something to show.

## Later

- AI text through an AFINA account, paid for with credits. The plugin uses the user's own key.
- Templates, reviews, deadlines, reminders, and donor PDF and data export are done on the AFINA
  website, not in the plugin.
