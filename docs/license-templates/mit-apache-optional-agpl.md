<!-- Canonical template: MIT OR Apache-2.0 with optional AGPL default feature (zengif pattern)
     Placeholders: <CRATE>, <VER>, <REPO>, <BRANCH>, <TIER_LABEL>, <API_LABEL>, <QA_LINE>, <OPT_AGPL_NOTE>, <SUPPLY_CHAIN_BLOCK> -->

## License & Support

`<CRATE>` itself is **MIT OR Apache-2.0**, at your option ([LICENSE-MIT](https://github.com/imazen/<REPO>/blob/<BRANCH>/LICENSE-MIT) / [LICENSE-APACHE](https://github.com/imazen/<REPO>/blob/<BRANCH>/LICENSE-APACHE)).

**Default features pull in commercial-permissive / AGPL-3.0 code.** <OPT_AGPL_NOTE> For a fully permissive dependency graph, disable defaults:

```toml
<CRATE> = { version = "<VER>", default-features = false, features = ["std"] }
```

**Imazen-Supported:** <TIER_LABEL> · **API (Semver):** <API_LABEL>

**Engineering & QA:** <QA_LINE>

Sustainably maintained by [Imazen](https://www.imazen.io) (15 years providing reliable OSS libraries, tools, and imaging servers). Want to use our default features or other `zen*` codecs in closed-source or SaaS projects? For as little as $1 (sliding scale by org size, 40% off for charities), an [All Products Pack](https://www.imazen.io/pricing) commercial-permissive license covers **ALL** of our products.

### Production Supply Chain

<!-- Generated/checked via zenutils/scripts/audit-prod-deps.py -->
<SUPPLY_CHAIN_BLOCK>
