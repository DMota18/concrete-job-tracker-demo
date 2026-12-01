# Marketing landing page (technical-SEO demo)

A single-file, dependency-free marketing landing page for the business, built to
demonstrate **technical SEO** done right. It is separate from the internal
tracker app — the tracker is a login-gated operations tool; this is the public
front a visitor would see.

## What it demonstrates

- **Semantic, accessible HTML** — one `<h1>`, sectioned content with
  `aria-labelledby`, real landmarks (`header`/`main`/`footer`/`nav`), image/link
  alt text, skip-friendly structure.
- **Metadata** — descriptive `<title>` and meta description, `canonical`,
  Open Graph + Twitter Card tags for link previews.
- **Structured data (JSON-LD)** — a `GeneralContractor` / `LocalBusiness` graph
  with `areaServed`, `geo`, `openingHours`, and a `makesOffer` list of services,
  so search engines can build a rich local result.
- **Crawl controls** — `robots.txt` and `sitemap.xml`.
- **Performance** — no frameworks, inline critical CSS, negligible JS; designed
  to score at or near 100 on Lighthouse for Performance/Best-Practices/SEO.

## Indexing is intentionally OFF

To keep this a portfolio/code artifact rather than a live search competitor, the
page ships with:

- `<meta name="robots" content="noindex, nofollow">` in `index.html`, and
- `Disallow: /` in `robots.txt`.

Search engines will not surface it. **To take it live for real:** remove the
`robots` meta tag, change `robots.txt` to `Allow: /`, and replace the
`https://www.example.com/` placeholders (and the `+1-000-...` phone /
`hello@example.com`) with the real domain and contact details.

## View / test it

```bash
# Serve locally and open http://127.0.0.1:8080/
python3 -m http.server 8080 --directory landing
```

Then run Lighthouse (Chrome DevTools → Lighthouse) or
`npx @lhci/cli autorun` against it to capture the score for your portfolio.

## Fill in before going live

- Real phone, email, and (optionally) street address in `index.html` and the
  JSON-LD block.
- The real domain in `canonical`, `og:url`, `robots.txt`, and `sitemap.xml`.
- An `og-image.jpg` (1200×630) for social link previews.
- Wire the "Free quote" button to your intake form or phone.
