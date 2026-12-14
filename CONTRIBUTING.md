# Contributing to the pragmaticBIM Reference

The Reference gets better through practice. Every project shows what works, what is missing, and what is superfluous.

## Feedback without Git

Write to [info@abstract.build](mailto:info@abstract.build) with the subject `[Referenz Feedback]`. A photo of an annotated book page is enough.

## Issues

Open an issue and describe the problem briefly: element, attribute, workflow, and project context.

## Pull requests

1. Fork the repository or create a branch.
2. Edit the affected YAML files: element definitions, attributes, value lists, or workflow descriptions.
3. Run the checks: `python -m pytest`.
4. Commit with a clear reason: **what** changes and **why**, ideally with a reference to the workflow.
5. Open a pull request into `main`. Small data changes from trusted authors can merge automatically, everything else goes to the maintainer. See [MERGE_POLICY.md](MERGE_POLICY.md).

You can also edit in the [web application](https://elementplan.pragmaticbim.ch): changes to the Reference are submitted as pull requests to this repository.

## What makes a good change

- a concrete workflow instead of an abstract wish for completeness
- a small, traceable change
- a reason from practice: what was unclear, wrong, or missing?
- respect the existing structure: goal → workflow → element → attribute

Keep requirements lean: no requirement without a benefit, as little as possible, as much as necessary.

## Catalogue folders

| Folder | Role |
| --- | --- |
| `documents/` | Project deliverables (plans, schedules, contracts) |
| `regulations/` | Norms and directives by edition; rules link via `rule_source.regulation` |
| `construction-methods/` | Bauverfahren: how a product class is built on site (Elementplan `ConstructionMethod`). Shared site gates in `_site-gates.yaml`. |
| `construction-details/` | Standard details at the interface between components, as parametric sections a solver can draw (Elementplan `ConstructionDetail`). One file per detail type and product combination. `detail_type` is a `DT-*` leaf from [values/detail-type.yaml](values/detail-type.yaml) ([schema classification](https://schema.pragmaticbim.ch/classification/detail-type.html)); `functions[].function` uses `IFN-*` from [values/interface-function.yaml](values/interface-function.yaml). |

One file per regulation edition under `regulations/`. Fields: `id`, `code`, `edition`, multilingual `name`, `publisher`, `jurisdiction`, `valid_from`, `valid_until`, `superseded_by`, `access` (`free` or `licensed`), `url`, optional `default_for` (jurisdictions, project goal levels, domains). `jurisdiction` and `default_for.jurisdictions` use lowercase ISO 3166-1 codes (e.g. `ch`); empty/`[]` means international. Do not copy norm text; paraphrase requirements in rules and cite the clause.

Workflows use the same `jurisdiction` field (not `countries`). Omit it for Allgemein; Swiss-norm workflows use `jurisdiction: [ch]`.

## SHACL rules

Every rule with `rule_status: shacl_defined` needs two fixture graphs under `tests/fixtures/rules/{rule-slug}/`:

- `pass.ttl` — a minimal `pbs:` graph that must conform (0 validation results)
- `fail.ttl` — a minimal graph that must produce at least one result on `https://schema.pragmaticbim.ch/ex/focus`, with a leading comment naming the clause it violates (e.g. `# VKF 15-15 Ziff. 3.2.3: basement column R 30 < R 60`)

`tests/test_rule_shacl.py` runs pySHACL on both. A new SHACL rule without fixtures fails CI.

Element identity in SHACL targets Reference classification URIs (`/mep-light-fixture`, …),
not IFC class IRIs. See [docs/element-identity-mapping.md](docs/element-identity-mapping.md).

## Writing style

Descriptions are maintained in German, English, French, and Italian. The rules under [`.cursor/rules/`](.cursor/rules/) describe the structure of element, attribute, workflow, document, and usage scenario descriptions and the style per language.

## License

By contributing you agree that your contribution is published under the [PragmaticBIM Standard License](LICENSE).
