# Source archive: where the outline normal set actually lives

This directory holds copies of the published sources behind `docs/CYGAMES_OUTLINE_SOURCES.md`.
The point is that nobody has to re-argue the claim or trust a summary: every file below is a
byte-for-byte copy of what its URL served on 2026-11-18, with the hash recorded, so a later session
can check a quotation against the artefact rather than against somebody's memory of it.

Two things to keep straight while reading it. First, the distinction between `primary` and
`secondary` is load-bearing here. Four distinct Cygames documents are primary — the 2018 deck, its own
follow-up Q&amp;A, the 2021 programme page and the engineers' tweet — and of those only the deck reaches
the mechanism, and it is about an *earlier* Cygames title, not about Umamusume. Second, none of the
three 2021 narrative accounts of the session was written by Cygames: they are trade press, a transcript
and a translation, all saying the second normal set is carried in the **UV set**, with no party at all
saying `tangent` except a community reconstruction of the shipped assets.

`manifest.json` is the machine-readable version of this table and carries more than it does:
author, venue, the basis for each date, the retrieval route and HTTP status, and a `could_not_obtain`
array recording what failed and why.

## What is here

| File | What it is | Source | sha256 | Class |
|---|---|---|---|---|
| `2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pdf` | The Unite Tokyo 2018 Cygames deck, all 79 pages. Pages 30–32 explain why a normal cannot ride in a UV channel at runtime and how the second set is moved into `tangent` at import. **Not Umamusume.** | <https://files.speakerdeck.com/presentations/8877976575cc44059765b24d471aac6e/UniteTokyo2018_Cygames.pdf> | `668fbbbf398e` | primary |
| `2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pages-12-30-31-32.txt` | Verbatim machine extraction of pages 12, 30, 31 and 32 of the PDF above, with a hand-written header | derived locally with pypdf | `be9fc6d34876` | primary |
| `2018-05-09_cygames-tech-blog_unite-tokyo-2018-followup-qa.html` | Cygames Engineers' Blog follow-up Q&amp;A for that talk. Fixes its title, speakers and date; says nothing about normals. | <https://tech.cygames.co.jp/archives/3128/> | `2b60873ac36d` | primary |
| `2018-05-09_cygames-tech-blog_unite-tokyo-2018-followup-qa.txt` | Plain-text extract of the same page | derived locally | `5b9cef9f845f` | primary |
| `2021-11-13_cygames-techcon2021_programme-page.html` | Cygames Tech Conference 2021 programme page. Names the three speakers of the 12:30 Day 1 session; contains **no** link to slides for it. | <https://techcon.cygames.jp/2021/> | `8c6fa2ccfc5a` | primary |
| `2021-11-13_cygames-techcon2021_programme-page.txt` | Plain-text extract of the programme page | derived locally | `16da53f7afe7` | primary |
| `2021-11-13_gamewatch_umamusume-3d-character-model.html` | GAME Watch's report of the 2021 session — the fullest published Japanese prose of the outline passage | <https://game.watch.impress.co.jp/docs/kikaku/1366154.html> | `163c3c3e0e24` | secondary |
| `2021-11-13_gamewatch_umamusume-3d-character-model.outline.txt` | Extract: byline plus the model/texture and outline sections, verbatim Japanese | derived locally | `db965fd09baf` | secondary |
| `2022-02-15_revent_logmi_umamusume-3dcg-model-spec-transcript.html` | First-person transcript of the spoken session (Logmi Business, republished by Re\|vent). The strongest wording for "a second outline normal set was added to the model". | <https://revent.8card.net/columns/70yb5l73al> | `dd9a6f3f2315` | secondary |
| `2022-02-15_revent_logmi_umamusume-3dcg-model-spec-transcript.outline.txt` | Extract: header, speakers and the outline section, verbatim Japanese | derived locally | `48f78718a86d` | secondary |
| `2022-03-20_uisdc_cn-translation-umamusume-3d-model.html` | Chinese rendering of the same session by 游戏葡萄, republished by 优设网. Keeps the literal token `UVset`. | <https://www.uisdc.com/pretty-derby-3d> | `281424c1cafd` | secondary |
| `2022-03-20_uisdc_cn-translation-umamusume-3d-model.outline.txt` | Extract: byline plus the 描边 section, verbatim Chinese | derived locally | `2a10b7316450` | secondary |
| `n.d._zhihu_umamusume-render-reconstruction-02-hair-body.reader.txt` | Community reconstruction of the shipped hair and body shading. Contains the line that the outline normals live in the tangent channel "not the second UV set the talk mentions". **Proxy-retrieved.** | <https://zhuanlan.zhihu.com/p/658955827> | `7739ba52b132` | secondary |
| `n.d._zhihu_umamusume-render-reconstruction-01-common.reader.txt` | Companion part 01, whose byline is also unavailable: export the tangents of the outline pass, set Tangents to Import. **Proxy-retrieved.** | <https://zhuanlan.zhihu.com/p/659394938> | `08573cb9bf2f` | secondary |
| `n.d._zhihu_umamusume-render-reconstruction-02-hair-body.http403.html` | What a direct fetch of the above actually returned: HTTP 403, a 650-byte anti-bot page. Kept as evidence of the block, not as a source. | <https://zhuanlan.zhihu.com/p/658955827> | `3b24890eb182` | unverified |
| `n.d._zhihu_umamusume-render-reconstruction-01-common.http403.html` | The same 403 body for the other article | <https://zhuanlan.zhihu.com/p/659394938> | `9e6b705494f8` | unverified |
| `2021-11-12_mdn-news_cygames-techcon-materials-preview.html` | MdN news item: Cygames pre-released only *part* of the conference materials, and posted part of this session's slides on Twitter | <https://mdn.co.jp/news/1686> | `1439e6d39176` | secondary |
| `2021-11-12_mdn-news_cygames-techcon-materials-preview.txt` | Plain-text extract of the MdN item | derived locally | `3ffcb939168b` | secondary |
| `2021-11-08_techcygames-session-announcement-tweet.json` | Cygames' own announcement of the session, retrieved as JSON. Four slide photographs are attached; **the images were not downloaded or read**. | <https://x.com/techCygames/status/1457603794561159170> | `22b7e2fa41e8` | primary |
| `n.d._speakerdeck_cygames-account-deck-index.csv` | Index of all 121 decks on the Cygames Speaker Deck account, built from pages 1–7. This is what establishes that no deck exists for the 2021 character session. | <https://speakerdeck.com/cygames> | `8ba9ca76d2a2` | unverified |

`n.d.` in a filename means no date could be read from the document. For the two Zhihu articles the
page body was never served, so the only dating evidence is a revision note in the text itself; see
`manifest.json`.

Sizes, media types and the full 64-character hashes are in `manifest.json`; the table above shows
twelve hex characters, which is enough to catch a wrong file and not enough to be a substitute for
the full value.

## Verifying a file later

Windows PowerShell 7, from the repository root. Single file:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\docs\references\2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pdf
```

Every file at once, against the manifest — this is the check worth running:

```powershell
$m = Get-Content .\docs\references\manifest.json -Raw | ConvertFrom-Json
$bad = 0
foreach ($f in $m.files) {
    $p = Join-Path .\docs\references $f.file
    $h = (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower()
    $n = (Get-Item -LiteralPath $p).Length
    if ($h -ne $f.sha256 -or $n -ne $f.bytes) { $bad++; "MISMATCH  $($f.file)  $h  $n" }
    else { "ok        $($f.file)  $($h.Substring(0,12))" }
}
"--- $bad mismatch(es) in $($m.files.Count) files ---"
```

Re-deriving the page extract from the archived PDF, so the quotation can be checked against the
deck itself rather than against my extract:

```powershell
python -c "from pypdf import PdfReader; r = PdfReader(r'docs\references\2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pdf'); print(len(r.pages)); print(r.pages[30].extract_text())"
```

(That prints page 31 of 79, which is the page numbered `31/79` in its own footer. `pypdf` is the only
dependency. If the CJK comes out as Kangxi radicals — `⽤` for `用`, `⾏` for `行` — that is the PDF's
own encoding, not a transcription error; see the header of the `.pages-12-30-31-32.txt` file.)

Searching the extracts for the two words the argument turns on. The extracts are plain UTF-8, so a
plain search works on them where it would fail on the PDF:

```powershell
Select-String -Path .\docs\references\*.txt -Pattern 'UVset' -Encoding UTF8
Select-String -Path .\docs\references\*.txt -Pattern '[Tt]angent|タンジェント|切线' -Encoding UTF8
```

The first returns exactly three hits: one each in the GAME Watch extract, the Re|vent transcript extract
and the uisdc extract, and nowhere else. The second returns hits in the Unite 2018 pages extract and in
both Zhihu reconstructions, and none at all in the three 2021 reports — note that the Zhihu hits include
`cotangent` from a code snippet, so read the matched lines rather than counting them. That asymmetry
*is* the finding.

## What is still missing

**No public slide deck exists for the 2021 Umamusume 3DCG character session.** This is now a checked
negative rather than an assumption. The programme page for the session carries no deck, PDF or slide
link of any kind; the Cygames Speaker Deck account holds 121 decks, among them the *other* two 2021
Cygames Tech Conference Umamusume sessions (コンテ制作事例 and 大規模シナリオ制作), but no deck for
this one; and MdN's pre-conference item says Cygames released only part of the materials, with part of
this session's slides appearing as photographs on the Cygames engineering Twitter account. Those four
photographs are referenced in the archived tweet JSON but were not downloaded, so whatever they show
is unchecked. Anyone who turns up a real deck should treat it as new evidence and redo the analysis,
because the deck would settle in one page what three secondary sources currently only hint at.

**The 2021 session's archive video was not located.** The programme page says archive footage is
viewable from the session-schedule detail, but that detail panel is script-driven and no video URL is
in the served HTML. Nothing in this archive comes from the video.

**The two Zhihu articles were never fetched directly.** Both returned HTTP 403 to a plain request,
twice over, and a CORS proxy answered 522. The text here came through a readability proxy, so it is
second-hand twice and the wording has not been compared against the page itself. They are secondary
sources regardless; the caveat only matters if someone wants to quote them.

**No discussion of `tangent` for Umamusume exists in any 2021 source, Japanese or Chinese.** Every one
of them says the outline normals are moved into the model's UV set. The `tangent` step is documented
by Cygames only for the earlier title in the 2018 deck, and observed on the shipped Umamusume assets
only by community reverse engineering. Anything in the repository that asserts the runtime channel for
Umamusume is making a supported inference, not quoting Cygames.
