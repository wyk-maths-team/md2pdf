# Sample document

A short Markdown file used to smoke-test `md2pdf`.

## Lists

- Pandoc parses this file as GitHub-flavoured Markdown.
- Headings, tables, quotes and code all render.

1. First
2. Second
3. Third

## Table

| Stage | Tool | Output |
| :--- | :--- | :--- |
| Parse | pandoc | HTML |
| Print | headless Chrome | PDF |

## Quote

> Print CSS controls the page: A4, 20mm margins, table headers repeated
> across page breaks, headings kept with the paragraph below them.

## Code

```bash
md2pdf example.md
```

Done.
