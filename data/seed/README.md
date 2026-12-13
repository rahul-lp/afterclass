# Workshop seed contract

Create one UTF-8 JSON file per workshop in [workshops/](workshops/). [The origami fixture](workshops/paper-folding.json) is a complete version 1 example. [The pour-over fixture](workshops/pour-over.json) provides a second subject for context isolation. The importer validates all files before writing.

## Fields

| Scope | Required | Optional |
| --- | --- | --- |
| Workshop | `schema_version` of `1`, `id`, `title`, `description`, `craft`, `instructor_name`, `illustrative`, nonempty `objectives`, `activities`, `sources`, and `knowledge` | |
| Activity | `id`, `title`, `description`, `materials`, `equipment`, nonempty ordered `steps` | |
| Step | `id`, `title`, `instruction` | `checkpoint`, `knowledge_ids` (defaults to an empty array) |
| Source | `id`, `title`, `kind`, `attribution` | `resource_url` (public HTTP or HTTPS link) |
| Knowledge item | `id`, `source_id`, `kind`, `text` | `techniques` (defaults to an empty array), `locator` (timestamp, page, or section) |

Source kinds are `recording`, `transcript`, `handout`, and `illustrative`. Knowledge kinds are `instruction`, `explanation`, `checkpoint`, `recommendation`, and `analogy`. Text fields contain nonempty plain text. Optional scalar fields can be omitted or set to `null`. Use empty arrays for materials or equipment if there are none. Unknown fields are rejected.

Use stable lowercase IDs with hyphens and a maximum of 80 characters. Workshop IDs are globally unique within the directory. Activity, source, and knowledge IDs are unique within their respective collections for one workshop. Step IDs are unique within an activity. A step's knowledge IDs and an item's source ID must target records in the same workshop. Steps are presented in the order supplied.

Use `illustrative: true` for material written for the demo. For real material use `illustrative: false`, credit the instructor or source, and include only passages and links you have permission to publish. Use `locator` for a verified location such as `00:03:42` or `Handout p. 2`. Preserve the instructor's phrasing where it matters. V1 fixtures are public catalogue data. Keep private learner corrections and private recordings out of these files.

Optional workshop fields include `held_on` (ISO date, YYYY-MM-DD) and `instructor_avatar` (local asset slug matching `frontend/public/mentors/<slug>.svg`).

## Update safely

- Keep IDs stable when correcting copy or adding a new step. Use a new ID for a new concept.
- Importing the same fixture again keeps the same logical records and source revisions. Changing a source or knowledge item adds a new content-hashed revision. The latest revision is used for new reads and older revisions remain stored. A changed source attribution also produces new revisions of its linked knowledge items.
- Removing activities, sources, or items from a workshop fixture removes them from current catalogue reads while preserving their rows. Removing an entire fixture does not delete the persisted workshop.
- The seed process only writes catalogue tables. Importing workshop changes leaves learner records intact.

Validate without writing to the database:

```sh
cd backend
uv run python -m app.seed --check
```

To validate a separate folder, set `WORKSHOP_SEED_DIR` before running the same command. To import after validation, remove `--check`. Run `alembic upgrade head` before the first import.
