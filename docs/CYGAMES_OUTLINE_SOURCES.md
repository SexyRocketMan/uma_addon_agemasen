# Where the outline normal set lives: the sourced record

This document replaces an internal paraphrase with the published record. The paraphrase said that the
Umamusume outline is an inverted model inflated along the normals, that the normals have to be adjusted
for a clean line, that adjusting them spoils shading, and that the adjusted normals are therefore moved
into the base model's UV set. Each of those clauses is confirmed or qualified below. The claim the
paraphrase is being used to support goes one step further, to the word `tangent`, and that step is not
in any 2021 source at all — which is why it is the spine of this document.

Everything cited here is archived byte-for-byte in `docs/references/`, with hashes in
`docs/references/manifest.json`. The commands in section 5 check each claim against those files offline.

## 1. The claim, and what would falsify it

The claim has three parts, and they are not equally supported.

**(a) The outline is an inverted hull inflated along a vertex normal.** This is stated plainly, in
Japanese, by the speakers and by the trade press that covered them, and again in Chinese by the
translation. It is the least contentious part and the part a reader should treat as settled.

**(b) The game ships two normal sets per character mesh, and one set cannot serve both uses.** Also
stated plainly, including as an explicit design decision ("we decided to prepare one more set of normal
information for the outline, separate from the shading one").

**(c) The outline set is carried in the UV set while authoring and occupies the `tangent` vertex
channel at runtime, which is what the shader's `Outline` pass reads as `TANGENT0`.** This is where the
record stops short. All three 2021 sources say the normals go into the model's **UV set** and none of
them says `tangent`; the file-and-import dance that ends in the tangent channel is documented by
Cygames, in detail, but for an *earlier title*; the only statement that Umamusume's own assets carry
the outline normals in the tangent channel comes from community reverse engineering. The mechanism is
one coherent mechanism, and (c) is the natural reading of all of it together, but it is an inference
with two supports of different quality, not a quotation.

What would falsify the claim, and what to look for:

A Cygames statement that the outline pass reads the shading normal, or a published outline shader that
inflates along `NORMAL`. A published deck showing the outline pass sampling a UV channel *at runtime* —
that would not falsify (b) but it would move (c) back one step and make the UV set the shipped slot
rather than the authoring slot. Evidence that the tangent channel of a shipped Umamusume mesh carries a
genuine orthonormal tangent basis with a normal map depending on it, and no second normal — that would
falsify (c) directly, since a channel cannot be both. And, on the shader side, an `Outline` pass that
displaces in clip space by a constant rather than along a transformed vertex normal: many toon outlines
do exactly that, and if this one did, the whole premise about needing a second normal set would collapse.

One thing that would not falsify the claim but is often mistaken for support: finding the same
mechanism on another title. Cygames used the technique before Umamusume. That is why the 2018 deck is
load-bearing rather than merely suggestive — but it transfers the *method*, not the fact.

Two existing documents in this repository already depend on this material and should keep working
unchanged: `docs/OUTLINES.md` states the conclusion in one line per layer, and
`docs/GAME_SHADING_RESEARCH.md` quotes the same GAME Watch passage in the original and in translation.
What this document adds to them is a separation they compress. `OUTLINES.md`'s bullet beginning
"Cygames: the 2021 talk says … and Cygames' own Unite Tokyo 2018 deck explains why …" joins a statement
about Umamusume to a statement about a different game; both are true, but only the first is about
Umamusume, and only the second uses the word `tangent`. Keeping the two apart is the whole point of
archiving the sources rather than citing them in passing.

## 2. Primary sources

Four items here are Cygames' own. Only the first bears on the claim.

### 2.1 Unite Tokyo 2018 deck — the load-bearing primary source

「運営中コンテンツにおける大型アップデート成功のための考え方とUnity最適化手法」, 金井大 and
稲田健人, Cygames, delivered at Unite Tokyo 2018 on 9 May 2018. 79 pages, PowerPoint export, PDF
`/CreationDate` 2018-05-10T09:24:32Z. Archived in full as
`2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pdf` (29,343,127 bytes).

**It is not about Umamusume, and this must be said plainly.** The deck never names its subject title
anywhere in extractable text; the string ウマ娘 does not occur in it. What it does say, on its own
pages, is that the subject is a game released in 2015, that it has more than 200 character types, that
a large update shipped in June 2017 built by a separate three-month team, and that the project moved
from Unity 5.1.2 to 5.4.5. The Umamusume session's own transcript dates that game to February 2021. A
title that was live in 2015 with 200-odd characters is not Umamusume, so whatever the 2018 subject is,
it is a different one. Anyone citing this deck must cite it as evidence of *how Cygames solved the
problem once*, not as evidence of what Umamusume ships.

Page 12 opens the character-quality section with the work item that frames everything after it:

> キャラの法線データを二重化
>
> "The character's normal data was duplicated." (literally: made twofold)

The problem is then laid out on page 30. The deck is talking about a title that, until that update,
did no lighting at all and therefore had no real shading normals — it had only normals bent for the
outline:

> 標準版まではライティングしておらず法線情報を持っていない。正確には、アウトライン用に調整された法線を保持している
>
> "Up to the standard version we did no lighting and held no normal information. More precisely, we
> were holding normals adjusted for the outline."

and then the constraint that makes it hard:

> Unityのメッシュデータは２つ以上の法線情報を保持できないため、ライティング時に問題となる
>
> "Because Unity's mesh data cannot hold two or more sets of normal information, this is a problem
> when lighting."

Page 31 is the page that carries the claim. It explains why the obvious hiding place — a spare UV
channel — does not work, and names the channel that does:

> Unityはスキニング結果が頂点シェーダーに渡ってくるため、UV2に法線を入れてもスキニングされた法線を算出できない
>
> "Because Unity hands the skinned result to the vertex shader, putting a normal into UV2 still does
> not let you compute a skinned normal."

> tangentに法線を持たせればスキニングの問題は解決するが、法線を埋め込む方法が見当たらない。MayaからのFBX出力時にtangentへアクセスできない
>
> "If the tangent carries the normal the skinning problem is solved, but we could not find a way to
> embed the normal: you cannot access the tangent when exporting FBX from Maya."

Page 32 gives the workaround, which is the actual mechanism behind "transferred into the UV set":

> UV2とUV3に法線情報を入れたFBXを別途用意し、UnityのFBXインポート時にUV2とUV3をtangentへ移動させる
>
> "Prepare a separate FBX with the normal information put into UV2 and UV3, and at Unity's FBX import
> move UV2 and UV3 into the tangent."

The deck's own diagram labels the split the whole argument rests on: スキニングされる for Vertex,
Normal, Tangent; スキニングされない for UV0. The verbatim text of all four pages is archived as
`2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pages-12-30-31-32.txt`.

**What this supports.** (b) completely: two normal sets, deliberately, because one cannot serve both.
(c) in its mechanism: the UV channel is the authoring carrier and the *tangent* is the runtime slot,
because a UV is not skinned and a tangent is. **What it does not do.** It does not say Umamusume does
this, and it does not name a shader attribute. It is a 2018 solution to a 2015 title's problem. Note
also that page 32 says UV2 *and* UV3 — two channels — while the 2021 session speaks of "the UV set" in
the singular. The deck does not say what the second slot carries, so treat "the second UV set" as a
loose description of a carrier whose exact width was never published.

### 2.2 Cygames Tech Conference 2021 programme page

<https://techcon.cygames.jp/2021/>, archived as `2021-11-13_cygames-techcon2021_programme-page.html`.
Cygames' own listing. It fixes the session in time and assigns it to three people: 11.13 Day 1,
12:30–13:30, 60 minutes, category ビジュアルアーツ, difficulty ★★☆ 普通, 出演者：渡辺 皇士 / 本間 俊介 /
中野 俊寛. The session abstract reads:

> 『ウマ娘 プリティーダービー』の3Dモデルキャラクターが様々な制約の中で如何にして作り上げられてきたか。
>
> "How Umamusume's 3D model characters were built up under all sorts of constraints."

**What this supports.** Nothing about normals. It is here because it is the authority for *who said
what and when*, and because of what it does not contain: there is no slide, deck or PDF link anywhere on
the page for this session, which is half the evidence for the negative in section 4.

### 2.3 Cygames Engineers' Blog follow-up Q&A

<https://tech.cygames.co.jp/archives/3128/>, archived as
`2018-05-09_cygames-tech-blog_unite-tokyo-2018-followup-qa.html`.

> 5/9に開催された Unite Tokyo 2018 にて、「運営中コンテンツにおける大型アップデート成功のための考え方とUnity最適化手法」という題名にて弊社の稲田と共に講演を行いました。…… 講演資料の公開と講演後に会場にて多数のご質問をいただきましたので……
>
> "At Unite Tokyo 2018, held on 9 May, I gave a talk together with our Inada under the title …, and
> we have published the talk materials; since we received many questions at the venue afterwards …"

**What this supports.** Only provenance for §2.1: the title, the two speakers, the date, and that the
slides were deliberately published. The seven questions it answers are about team size, optimisation
flow, data QC, shadow-map algorithm, polygon count, ETC2 on iOS and repository layout. None of them
touches normals, UVs or the outline. It contains no Japanese quote supporting the claim, and it would be
wrong to cite it as if it did.

### 2.4 @techCygames announcement tweet

<https://x.com/techCygames/status/1457603794561159170>, archived as
`2021-11-08_techcygames-session-announcement-tweet.json` (retrieved as JSON from X's syndication
endpoint; the date 2021-11-08 is the payload's own `created_at`).

> 本講演では『#ウマ娘』の3Dモデルキャラクターが様々な制約の中でいかにして作り上げられてきたかをご紹介します。
>
> "In this session we introduce how Umamusume's 3D model characters were built up under all sorts of
> constraints."

**What this supports.** Again only provenance, plus one useful negative: the tweet carries four
photographs of slides, and those photographs are the "part of the slides" that Cygames did release.
They were not downloaded or read for this archive, so nothing here rests on them.

## 3. Secondary sources

None of the three 2021 narrative accounts of the session was written by Cygames. They are trade press,
a transcript and a translation, and a reader should weigh each accordingly. The pattern in the counts
below is the finding: the token `UVset` occurs exactly once in each of the three texts, and the tokens
`tangent`, `Tangent` and タンジェント occur zero times in all three.

### 3.1 GAME Watch, 吹越友一, 2021-11-13

<https://game.watch.impress.co.jp/docs/kikaku/1366154.html>. Byline 2021年11月13日 17:58 — the day of
the talk. The fullest published Japanese prose of the session, and the source the internal paraphrase
was clearly drawn from:

> アウトラインは、面を反転し、法線の方向に膨らませたモデルを生成することで実現している。
>
> "The outline is realised by generating a model with its faces inverted and inflated in the direction
> of the normals."

> 大元のモデルにシェーディング用の法線をもたせ、アウトライン用の法線調整を施したアウトライン用モデルから大元のモデルのUVsetの中に移し替えることでそれぞれに適した法線情報を両立させている。
>
> "The base model is given the shading normals, and the outline-adjusted normals are transplanted from
> the outline model into the base model's UVset, so that each ends up with the normal information
> suited to it."

**Supports** (a) and (b) outright and (c)'s authoring half — the UV set is named, the token `UVset`
appears once. **Does not support** the runtime half: the article nowhere says `tangent`, and the
mechanism it describes stops at the UV set. **Contradicts** nothing.

### 3.2 Re|vent (Sansan) republication of the Logmi Business transcript, 2022-02-15

<https://revent.8card.net/columns/70yb5l73al>, published 2022.2.15, part 1 of 2. This is a first-person
transcript of the spoken session, not the slides — the lines are attributed to 渡辺, 本間 and 中野 — and
it is the closest thing to the talk's own words that exists in public. It is more explicit than GAME
Watch about the *decision*:

> 1つの法線では、アウトラインとシェーディングのクオリティを両立するのが難しいことがわかるかと思います。今回は解決策として、シェーディング用とは別にもう1つ、アウトライン用の法線情報をキャラモデルに用意することにしました。
>
> "You can see that with one set of normals it is difficult to satisfy the quality of both the outline
> and the shading. As the solution this time, we decided to prepare on the character model one more
> set of normal information for the outline, separate from the shading set."

> 大元のモデルにシェーディング用の法線を持たせ、アウトライン用の法線調整を施したアウトライン用モデルから、大元のモデルのUVsetの中に移し替えることで、それぞれに適した法線情報を両立させました。
>
> "We gave the base model the shading normals, and transplanted the outline-adjusted normals from the
> outline model into the base model's UVset, so that each has normal information suited to it."

**Supports** (a) and (b) most strongly of all, and (c)'s authoring half. **Does not support** the
runtime half: タンジェント and `tangent` do not occur. **Contradicts** nothing. Note what a transcript
cannot give you: it reproduces speech, so it carries the same UV-set wording as the slides presumably
did, and it cannot tell you whether a slide image showed the tangent channel while the speaker said
"UV set".

### 3.3 uisdc / 游戏葡萄, 2022-03-20

<https://www.uisdc.com/pretty-derby-3d>, byline 2022/03/20, author line 游戏葡萄, editor 土拨鼠,
republished by 优设网; the same article also appears at hxsd.com and game.xiaomi.com, which is what
identifies it as a GameGrape piece. It is a Chinese rendering of the same session's content, and its
provenance is not stated on the page — whether the translator worked from slides, from GAME Watch, or
from a recording is not said, so it cannot be used to corroborate the slide wording independently.

> 具体来说，是在初始模型上搭载着色用的法线信息，然后将用来描边的角色模型里的描边法线信息，转换到初始模型的 UVset 里，从而实现两种法线信息同时成立的效果。
>
> "Concretely, the base model carries the normal information for shading, and then the outline normal
> information from the outline model is converted into the base model's UVset, so that both kinds of
> normal information hold at once."

**Supports** (a), (b) and (c)'s authoring half, and preserves the literal token `UVset` through
translation, which is worth having: it shows the wording did not come from an English paraphrase.
**Does not support** the runtime half. **Contradicts** nothing.

### 3.4 MdN Design Interactive, 2021-11-12 — evidence about the deck, not about the normal

<https://mdn.co.jp/news/1686>, dated 2021.11.12 Fri, the day before the conference. It reports that
Cygames is 「資料の一部を先行公開」している — pre-releasing *part* of the materials — singles out this
session as the most anticipated, and says that 「講演に使うスライドの一部」 was posted on the Cygames
engineering Twitter account, citing the tweet archived in §2.4. **Supports** only the negative in
section 4: the public artefacts for this session were partial, and were photographs. It says nothing
whatever about normals.

### 3.5 Zhihu community reconstruction, parts 01 and 02 — the only source for the runtime channel

<https://zhuanlan.zhihu.com/p/658955827> (【02】头发和身体) and <https://zhuanlan.zhihu.com/p/659394938>
(【01】通用部分). Neither page could be fetched directly: both answered HTTP 403 with a 650-byte
anti-bot document, archived beside the extracts as `*.http403.html`. The text was obtained through the
`r.jina.ai` reader proxy, so it is second-hand twice and has not been compared against a direct fetch.
No byline or publication date is available; the part-02 text carries edit notes dated 2023.10.07 and
2023.10.16, and the filenames therefore use `n.d.`.

These are not reports of the talk. They are attempts to rebuild the shipped shading from captured
frames, and part 02 contains the sentence the whole runtime half of the claim rests on:

> tips：描边用到的修改后的法线存在切线信息中，而不是分享中说的第二套uv
>
> "Tip: the modified normals used for the outline are stored in the tangent information, and not in
> the second UV set that the talk mentions."

Part 01 says the same thing procedurally, and adds an import instruction that would be meaningless if
the channel were a real tangent basis:

> 需要在IGPA中导出正确的法线、切线（如果有，在描边所在的pass）……
>
> "… you need to export the correct normals and tangents (if present, in the pass where the outline
> is) …"
>
> 需要注意如果模型有自定义的切线信息，需要将Tangents设为Import
>
> "… note that if the model has custom tangent information, Tangents must be set to Import."

**Supports** (c)'s runtime half, and only (c)'s runtime half. It also attributes the "second UV set"
wording to the talk (分享), which is consistent with every 2021 primary-adjacent source above and is
the reason the two statements are complementary rather than contradictory. **Should not be trusted
beyond that**: it is one enthusiast's reconstruction, its tooling (IGPA frame capture) is described in a
third post, its method is not peer reviewed, and the note "Tangents must be Import" is an artefact of
their own Unity import settings, not a claim about how Cygames ships the asset.

## 4. What this settles, and what it does not

**Settled, on primary or well-corroborated evidence.** The outline is an inverted hull inflated along a
vertex normal. Umamusume's character meshes carry two normal sets, one for shading and one adjusted by
hand for the outline, and the artists adjust the outline set by editing normal angles directly, with
some in-house tooling but substantially by hand. The two sets exist because a single set cannot deliver
both a clean, unbroken outline and clean shading — adjusting for one visibly damages the other, and the
talk's own before-and-after images show the outline breaking up under shading normals and the rim and
shadow going wrong under outline normals. The authoring carrier for the outline set is a UV channel of
the base model, stated in the same words by a trade-press report, a transcript and a translation.

**Settled about the mechanism, for a different title.** Cygames has documented, on its own slides, the
complete chain: Unity meshes hold one normal set, a UV channel cannot work at runtime because UVs are not
skinned, the tangent is skinned and therefore can, Maya cannot export a normal into the tangent, so a
companion FBX is authored with the normals in UV2/UV3 and a Unity import step moves them into the
tangent. That is the same chain the claim describes, and it is stated by the party that would know.

**Not settled, and should not be asserted as though it were.** That Umamusume's own meshes carry the
outline normals in the tangent channel is supported by one 2018 deck about another game and by one
community reconstruction — not by any Cygames statement about Umamusume. That the 2021 session *said*
tangent is false on the available evidence: no 2021 source in Japanese or Chinese uses the word, and the
transcript reproduces the UV-set sentence in the speaker's own voice. That a shader attribute
`TANGENT0` appears in the `Outline` pass of the game's character shader is a statement about the shipped
program, checkable against the extracted shader and not addressed by any source in this archive; this
document sources the published record around that observation, it does not replace it.

**A verified negative, which is part of the result.** No public slide deck exists for the 2021 Umamusume
3DCG character session. The programme page for it carries no deck link; the Cygames Speaker Deck account
holds 121 decks, including the *other* two 2021 Cygames Tech Conference Umamusume sessions but not this
one; and MdN's pre-conference item describes the released material as partial, with slide photographs on
Twitter standing in for a deck. So the claim cannot be settled by finding the slides, and any future
document that presents a 2021 Umamusume slide showing the tangent channel is either a photograph from
that tweet, a leaked asset, or invented. Nobody should write "the deck says" about this session.

Two smaller things worth recording because they are easy to get wrong. The talk names a "UVset", singular,
while the 2018 deck moves the normal through UV2 *and* UV3 — two channels — so "the second UV set" is a
loose description of a two-channel carrier rather than a precise one. And the 2018 deck's subject is
never named, so it should not be silently upgraded to Umamusume by anyone reading a secondary summary
that implies otherwise.

## 5. How to re-verify

All commands run from the repository root, in PowerShell 7, and touch only files in this repository.
Every claim above is checkable from the archive alone; only re-checking a source against the live web
needs a network.

Check every archived file against `manifest.json` in one pass. This catches a re-saved, re-encoded or
truncated file, and it is the first thing to run in a future session:

```powershell
$m = Get-Content .\docs\references\manifest.json -Raw | ConvertFrom-Json
foreach ($f in $m.files) {
    $p = Join-Path .\docs\references $f.file
    $h = (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLower()
    if ($h -ne $f.sha256 -or (Get-Item -LiteralPath $p).Length -ne $f.bytes) { "MISMATCH $($f.file)" }
}
```

Re-derive pages 30 to 32 of the 2018 deck from the archived PDF, which is how §2.1's quotes were
produced and the only way to check them against the deck rather than against my extract:

```powershell
python -c "from pypdf import PdfReader; r = PdfReader(r'docs\references\2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pdf'); print(r.pages[29].extract_text()); print(r.pages[30].extract_text()); print(r.pages[31].extract_text())"
```

The indices are zero-based, so `pages[29]` is the page whose own footer reads `30/79`. If the kanji come
out as Kangxi radicals — `⽤` for 用, `⾏` for 行, `⼆` for 二 — that is the PDF's encoding, not damage to
the file; normalise before searching:

```powershell
python -c "import unicodedata; s=open(r'docs\references\2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pages-12-30-31-32.txt', encoding='utf-8').read(); print(unicodedata.normalize('NFKC', s).count('アウトライン用'))"
```

Confirm the asymmetry that carries the argument — that the tangent wording exists in the 2018 material
and in the community reconstruction, and in none of the three 2021 reports:

```powershell
Select-String -Path .\docs\references\*.txt -Pattern 'UVset' -Encoding UTF8
Select-String -Path .\docs\references\*.txt -Pattern '[Tt]angent|タンジェント|切线' -Encoding UTF8
```

Confirm the negative about the deck: no slide link on the programme page, and no deck for this session
on the Cygames account.

```powershell
Select-String -Path .\docs\references\2021-11-13_cygames-techcon2021_programme-page.html -Pattern 'speakerdeck|\.pdf|スライド資料' -Encoding UTF8
Import-Csv .\docs\references\n.d._speakerdeck_cygames-account-deck-index.csv | Where-Object { $_.title -match '3DCG|ウマ娘' } | Format-Table p, slug, title -AutoSize
```

The first returns nothing for this session. The second returns the two 2021 Cygames Tech Conference
Umamusume decks (コンテ制作事例 and 大規模シナリオ制作), the two 2025–2026 Umamusume decks, and one
3DCG *background*-production deck — and no 3DCG character deck at all, which is the shape of the
negative. Read the `title` column on full width; `Format-Table` truncates it.

Finally, to check that a sentence in §2 or §3 is really in the source and not in my prose, the focused
extracts are the fast path: `*.outline.txt` for the three 2021 reports, and
`*.pages-12-30-31-32.txt` for the deck. Each extract's header records where it came from and what it is
not.

## 6. References

1. Cygames, 金井大 and 稲田健人, 「運営中コンテンツにおける大型アップデート成功のための考え方とUnity最適化手法」, Unite Tokyo 2018, 2018-05-09. Primary. <https://files.speakerdeck.com/presentations/8877976575cc44059765b24d471aac6e/UniteTokyo2018_Cygames.pdf> — local: `docs/references/2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pdf`
2. Verbatim extraction of pages 12, 30, 31 and 32 of the above. Local only: `docs/references/2018-05-09_unite-tokyo-2018_cygames-large-update-unity-optimisation.pages-12-30-31-32.txt`
3. Cygames Engineers' Blog, 「【Unite Tokyo 2018 フォローアップ】…」, follow-up Q&A, 2018-05-09. Primary. <https://tech.cygames.co.jp/archives/3128/> — local: `docs/references/2018-05-09_cygames-tech-blog_unite-tokyo-2018-followup-qa.html`
4. Cygames, Cygames Tech Conference 2021 programme page, event 2021-11-13/14. Primary. <https://techcon.cygames.jp/2021/> — local: `docs/references/2021-11-13_cygames-techcon2021_programme-page.html`
5. @techCygames, session announcement tweet, 2021-11-08. Primary. <https://x.com/techCygames/status/1457603794561159170> — local: `docs/references/2021-11-08_techcygames-session-announcement-tweet.json`
6. 吹越友一, 「涙・瞳・汗までこだわる！ 「ウマ娘」3Dキャラモデル制作のノウハウを伝授」, GAME Watch (Impress), 2021-11-13 17:58. Secondary. <https://game.watch.impress.co.jp/docs/kikaku/1366154.html> — local: `docs/references/2021-11-13_gamewatch_umamusume-3d-character-model.html`, extract `…outline.txt`
7. ログミーBusiness transcript, republished by Re|vent (Sansan), 「“ウマ娘”の魅力を最大限に表現するために　かわいさ・スポ根・臨場感を実現する3DCGモデル仕様制定」, 2022-02-15. Secondary. <https://revent.8card.net/columns/70yb5l73al> — local: `docs/references/2022-02-15_revent_logmi_umamusume-3dcg-model-spec-transcript.html`, extract `…outline.txt`
8. 游戏葡萄 (editor 土拨鼠), 「去年日本最大手游爆款《赛马娘》，是怎么做3D模型的？」, uisdc, 2022-03-20. Secondary. <https://www.uisdc.com/pretty-derby-3d> — local: `docs/references/2022-03-20_uisdc_cn-translation-umamusume-3d-model.html`, extract `…outline.txt`
9. MdN Design Interactive, 「サイゲームスがウマ娘3Dキャラの制作苦労話について、資料を先行公開」, 2021-11-12. Secondary. <https://mdn.co.jp/news/1686> — local: `docs/references/2021-11-12_mdn-news_cygames-techcon-materials-preview.html`
10. Zhihu 专栏, 「【02】赛马娘角色渲染还原--头发和身体」, n.d. (edits noted 2023-10-07, 2023-10-16). Secondary, community reverse engineering. <https://zhuanlan.zhihu.com/p/658955827> — local: `docs/references/n.d._zhihu_umamusume-render-reconstruction-02-hair-body.reader.txt` (proxy-retrieved; direct fetch archived as `…http403.html`)
11. Zhihu 专栏, 「【01】赛马娘角色渲染还原--通用部分」, n.d. Secondary, community reverse engineering. <https://zhuanlan.zhihu.com/p/659394938> — local: `docs/references/n.d._zhihu_umamusume-render-reconstruction-01-common.reader.txt` (proxy-retrieved; direct fetch archived as `…http403.html`)
12. Cygames Speaker Deck account, 121-deck index built for this archive. Unverified (derived). <https://speakerdeck.com/cygames> — local: `docs/references/n.d._speakerdeck_cygames-account-deck-index.csv`
13. Machine-readable metadata for every file above, including the record of what could not be obtained and why: `docs/references/manifest.json`. Index and verification commands: `docs/references/README.md`.
14. `docs/OUTLINES.md` in this repository — the four-layer argument the sources above underpin. Not modified by this archiving run; cited so the connection is explicit.
15. `docs/GAME_SHADING_RESEARCH.md` in this repository, §3 — an earlier transcription of the GAME Watch outline passage. Not modified by this archiving run.
