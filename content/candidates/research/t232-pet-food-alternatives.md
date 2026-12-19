# T-232 record: Reg. 767/2009 Annex II pet-food alternatives, and the consolidation check

> **This file is not content.** It records why K02 produced no term candidates for the Annex II pet-food
> alternatives, quotes the stored text they are read from, and records whether a later consolidation of 767/2009
> exists. Nothing here is a rule, a term, a value or a verdict, and nothing marks coverage or acceptance. The
> candidates come only from `nutrivo content terms` (two keys, each language's own stored text) and are accepted or
> rejected by a person in /admin/terms.

Prepared 18 Dec 2026 for T-232 (#634) by a Claude Code session.

## Why there were none

1. **No group named Annex II.** `content/candidates/eu-core-terms.yaml` had groups for Art. 15, Art. 17 and Annex VII
   only, so no model was ever asked for Annex II point 3(b) or point 5. None of the 95 staging candidates could be one
   of them.
2. **The replaced term was split by consolidation markers.** Read line by line, as K01/K02 cut units, the consolidated
   text prints point 5's replaced fat term inside EUR-Lex amendment markers over three lines (en `‘` / `►M4` /
   `crude fat ◄ ’`; de `„` / `►M4` / `Rohfett ◄ “`; sv `”` / `►M4` / `råfett ◄ ”`). Every read of it would have
   failed the one-printed-line check. Term units are now read as rendered, without the markers (docs/12).
3. **Point 3(b) lists other languages' expressions.** Every language version prints the whole list (the Swedish text
   prints `på engelska ”pet food”`), so only the expression a text gives for its own language may be its term. Of the
   five stored languages, the text gives one of its own only in en and fi.

## Consolidation check (K01)

- CELLAR (`publications.europa.eu/webapi/rdf/sparql`, the K01 source) lists the consolidations of 32009R0767 as
  02009R0767-20100901, 02009R0767-20180101 and 02009R0767-20181226.
- The acts CELLAR records as amending 32009R0767 are 32010R0568 (2010-06-29), 32010R0939 (2010-10-20), 32017R2279
  (2017-12-11) and 32018R1903 (2018-12-05). None is later than the 2018-12-26 consolidation.
- `nutrivo sources fetch --dry-run --celex 32009R0767 --lang en` on 18 Dec 2026 resolved to 02009R0767-20181226 with
  sha256 `da76a11a…5eb45567`, the body staging stores. So no later consolidation exists and nothing new was fetched.

## The stored text, verbatim (rendered, markers dropped)

| Language | sha256 of the stored body | Recording |
|---|---|---|
| en | `da76a11aad7e584f7cdb4c7ef89142e767b30b5e0fc0881e9402e9440eb45567` | `c1df7a69bdf2de16` |
| sv | `a250159a0e8496b3db0be6e5f5f54ddf53213e65939d33dd2741b2b4c24de59b` | `b16e707a4302a3bc` |
| da | `bacf828805efd43ff19348e32a07027260204c909b5c8d298444599eba7ca4ad` | `7585be7f2e9f3ae1` |
| fi | `af28e88422f740c738d4edd976faccbac55f885b9b8e99eba2d68e4fec1d3c8e` | `c15754457991a9ba` |
| de | `2ad420c18761bb31adccaa79260bd9eb3df7e69372a783f1ff2a9b8837cb5418` | `60bea58479836339` |

### Annex II point 5

en: 5. Without affecting the analytical methods, for pet food the expression ‘crude protein’ may be replaced by ‘protein’, ‘crude fat’ may be replaced by ‘fat content’ and ‘crude ash’ may be replaced by ‘incinerated residue’ or ‘inorganic matter’.

sv: 5. Utan att det påverkar de analysmetoder som används får uttrycket ”råprotein” ersättas med ”protein”, ”råfett” ersättas med ”fettinnehåll” och ”råaska” ersättas med ”förbrända rester” eller ”oorganiska ämnen” för sällskapsdjursfoder.

da: 5. Uden at det berører analysemetoderne, kan udtrykket »råprotein« erstattes af »protein«, »råfedt« kan erstattes af »fedtindhold«, og »råaske« kan erstattes af »forbrændt rest« eller »uorganisk stof« i forbindelse med foder til selskabsdyr.

fi: 5. Ilmaisu ”raakavalkuainen” voidaan lemmikkieläinten ruuan osalta korvata ilmaisulla ”valkuainen”, ”raakarasva” voidaan korvata ilmaisulla ”rasvapitoisuus” ja ”tuhka” voidaan korvata ilmaisulla ”hehkutusjäännös” tai ”epäorgaaninen aines”, sanotun kuitenkaan vaikuttamatta määritysmenetelmiin.

de: 5. Unbeschadet der Analyseverfahren kann bei Futtermitteln für Heimtiere der Ausdruck „Rohprotein“ ersetzt werden durch „Protein“, „Rohfett“ durch „Fettgehalt“ und „Rohasche“ durch „Ascherückstand“ oder „anorganischer Stoff“.


### Annex II point 3(b)

en: (b) in the designation of feed for pets the following expressions shall be allowed: in Bulgarian ‘храна’; in Spanish ‘alimento’; in Czech the designation ‘kompletní krmná směs’ may be replaced by ‘kompletní krmivo’ and ‘doplňková krmná směs’ may be replaced by ‘doplňkové krmivo’; in English ‘pet food’; in Italian ‘alimento’; in Hungarian ‘állateledel’; in Dutch ‘samengesteld voeder’; in Polish ‘karma’; in Slovenian ‘hrana za hišne živali’; in Finnish ‘lemmikkieläinten ruoka’; in Estonian ‘lemmikloomatoit’; in Croatian ‘hrana za kućne ljubimce’.

sv: b) För sällskapsdjursfoder ska följande uttryck vara tillåtna: På bulgariska ”храна”, på spanska ”alimento”, på tjeckiska kan beteckningen ”kompletní krmná směs” ersättas med ”kompletní krmivo” och ”doplňková krmná směs” kan ersättas med ”doplňkové krmivo”, på engelska ”pet food”, på italienska ”alimento”, på ungerska ”állateledel”, på nederländska ”samengesteld voeder”, på polska ”karma”, på slovenska ”hrana za hišne živali”, på finska ”lemmikkieläinten ruoka”, på estniska ”lemmikloomatoit”, på kroatiska ”hrana za kućne ljubimce”.

da: b) Følgende udtryk er tilladt som betegnelse for foder til selskabsdyr: på bulgarsk »храна«, på spansk »alimento«, på tjekkisk kan betegnelsen »kompletní krmná směs« erstattes af »kompletní krmivo«, og »doplňková krmná směs« kan erstattes af »doplňkové krmivo«, på engelsk »pet food«, på italiensk »alimento«, på ungarsk »állateledel«, på nederlandsk »samengesteld voeder«, på polsk »karma«, på slovensk »hrana za hišne živali«, på finsk »lemmikkieläinten ruoka«, på estisk »lemmikloomatoit«, på kroatisk »hrana za kućne ljubimce«.

fi: b) lemmikkieläinten rehun nimityksiksi sallitaan seuraavat ilmaisut: bulgarian kielellä ”храна”; espanjan kielellä ”alimento”; tšekin kielellä ”kompletní krmná směs” voidaan korvata nimityksellä ”kompletní krmivo” ja ”doplňková krmná směs” voidaan korvata nimityksellä ”doplňkové krmivo”; englannin kielellä ”pet food”; italian kielellä ”alimento”; unkarin kielellä ”állateledel”; hollannin kielellä ”samengesteld voeder”; puolan kielellä ”karma”; sloveenin kielellä ”hrana za hišne živali”; suomen kielellä ”lemmikkieläinten ruoka”; viron kielellä ”lemmikloomatoit”; kroaatin kielellä ”hrana za kućne ljubimce”.

de: b) bei der Bezeichnung von Futtermitteln für Heimtiere sind folgende Bezeichnungen zulässig: im Bulgarischen „храна“; im Spanischen „alimento“; im Tschechischen kann die Bezeichnung „kompletní krmná směs“ ersetzt werden durch „kompletní krmivo“ und kann die Bezeichnung „doplňková krmná směs“ ersetzt werden durch „doplňkové krmivo“; im Englischen „pet food“; im Italienischen „alimento“; im Ungarischen „állateledel“; im Niederländischen „samengesteld voeder“; im Polnischen „karma“; im Slowenischen „hrana za hišne živali“; im Finnischen „lemmikkieläinten ruoka“; im Estnischen „lemmikloomatoit“; im Kroatischen „hrana za kućne ljubimce“.


## For the reviewer

- The replaced term is reported as each text prints it in point 5 (fi `”tuhka”`, matching `— Tuhka` in the stored
  Finnish Annex VII); the link to `crude_ash` is the targets file's. Check both against the stored text.
- Point 3(b) names no expression it replaces for English or Finnish (it does for Czech), so `pet_food` carries no
  `replaces`. Whether a designation may use it instead of the Art. 15(a) type-of-feed designation is the accepting
  person's link on EU.767.TYPE_OF_FEED (D-31), not something extraction decides.
- Point 3(a) (synonyms in Czech, German, Greek and Italian, not limited to pet food) is outside T-232.
