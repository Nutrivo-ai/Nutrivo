# T-226 record: does the act print a wording for SPECIES_AND_USE, PET_FOOD_CONTACT, EMPHASIS_PERCENTAGE and LANGUAGE? (D-47 item 3)

> **This file is not content.** It records, for each of the four provisions T-226 (#606) names, whether the stored
> consolidated text of Reg. 767/2009 prints a wording that a term group could point to, with the stored text quoted
> verbatim in every language. Nothing here is a rule, a term, a value or a verdict, and nothing marks coverage or
> acceptance. D-47 item 3: a term group joins content/candidates/eu-core-terms.yaml only where the act prints a
> wording; otherwise the rule stays withheld `data_missing` with a gap. Never from label convention, memory or a
> translation.

Prepared 15 Dec 2026 for T-226 (#606) by a Claude Code session. The founder's gate is unchanged: no term is proposed
below, so nothing reaches /admin/terms from this task.

## Result

| Target | Provision (as the target points) | Wording printed in the act? | Term group added |
|---|---|---|---|
| EU.767.SPECIES_AND_USE | Art. 17(1)(a), (b); Annex II point 4 | **No**, in none of en, sv, da, fi, de | none |
| EU.767.PET_FOOD_CONTACT | Art. 19 | **No**, in none of en, sv, da, fi, de | none |
| EU.767.EMPHASIS_PERCENTAGE | Art. 17(2)(a) | **No**, in none of en, sv, da, fi, de | none |
| EU.767.LANGUAGE | Art. 14(1) | **No**, in none of en, sv, da, fi, de | none |

Each provision describes what the label must give (the species, instructions, a telephone number or other means,
a name and percentage, the language) and quotes no words for it. So, as T-214 found for Art. 15(b) to (e), none of
the four has a term to link, and under D-47 items 2 and 3 each rule stays withheld `data_missing`, and its
node × domain partial with a gap, until a founder decides otherwise. Whether any of them could be detected another
way (D-46 detectors cover only Art. 15(c), (d) and (e)) is not decided here.

## Method

- **Stored source.** The bodies are the recorded EUR-Lex manifestations in `worker/tests/recordings/eurlex/`. Their
  sha256 is identical to the sha256 staging stored for 02009R0767-20181226 in each language, as reported by
  `nutrivo sources fetch` (status `unchanged`) in content-staging run 49506038095 of 15 Dec 2026:

  | Language | sha256 (recording = staging's stored body) | Staging source id (prefix) |
  |---|---|---|
  | en | `da76a11aad7e584f7cdb4c7ef89142e767b30b5e0fc0881e9402e9440eb45567` | `64f27a91` |
  | sv | `a250159a0e8496b3db0be6e5f5f54ddf53213e65939d33dd2741b2b4c24de59b` | `b2926c31` |
  | da | `bacf828805efd43ff19348e32a07027260204c909b5c8d298444599eba7ca4ad` | `8deb37f3` |
  | fi | `af28e88422f740c738d4edd976faccbac55f885b9b8e99eba2d68e4fec1d3c8e` | `574ef566` |
  | de | `2ad420c18761bb31adccaa79260bd9eb3df7e69372a783f1ff2a9b8837cb5418` | `039d4215` |

- **Units.** Each unit (Art. 14, Art. 17, Art. 19, Annex II) was cut with `nutrivo_worker.content.articles.split_units`,
  the splitter K01/K02 use. The paragraph and point were then taken by their printed markers (`1.`, `(1)`, `(a)`,
  `a)`), skipping consolidation markers (▼).
- **"Prints a wording".** Where the stored text prescribes words, it prints them between quotation marks in every
  language. Examples are Art. 17(1)(d) (en ‘use before …’) and (1)(e) (en the heading ‘composition’), the provisions
  behind the existing groups EU.767.TERMS.MINIMUM_STORAGE_LIFE and HEADING_COMPOSITION.
  - The check looked for any quotation mark (‘ ’ “ ” „ « » ‚ ‹ › ") in each point.
  - **Positive control:** the same check finds them in Art. 17(1)(d) and (e) in all five languages (en ‘ ’, sv ”,
    da « », fi ”, de „ “).
  - It found none in any point below, in any language. A person reading the quotes below can confirm this.

## The stored text, verbatim

### EU.767.SPECIES_AND_USE (Art. 17(1)(a) and (b), with Annex II point 4 where (b) refers to it)

**Art. 17(1)(a)**

en:

> the species or categories of animals for which the compound feed is intended;

sv:

> Den djurart eller djurkategori som foderblandningen är avsedd för.

da:

> dyrearter eller dyrekategorier, som foderblandingen er beregnet til

fi:

> eläinlajit tai -ryhmät, joille rehuseos on tarkoitettu;

de:

> die Tierarten oder Tierkategorien, für die das Mischfuttermittel bestimmt ist;

**Art. 17(1)(b)**

en:

> the instructions for proper use indicating the purpose for which the feed is intended; such instructions shall, where applicable, be in accordance with point 4 of Annex II;

sv:

> Anvisningar för hur foderblandningen ska användas och vilket syfte den har. Sådana instruktioner ska i förekommande fall överensstämma med punkt 4 i bilaga II.

da:

> brugsanvisning med angivelse af det formål, som foderet er beregnet til; sådanne anvisninger skal i givet fald være i overensstemmelse med bilag II, punkt 4

fi:

> rehun oikeaa käyttöä koskevat ohjeet, joista ilmenee myös sen käyttötarkoitus; tällaisten ohjeiden on soveltuvin osin oltava liitteessä II olevan 4 kohdan mukaisia;

de:

> die Hinweise für die ordnungsgemäße Verwendung unter Angabe des Zwecks, für den das Futtermittel bestimmt ist; solche Hinweise stehen, soweit einschlägig, in Einklang mit Anhang II Nummer 4;

**Annex II point 4**

en:

> The instructions for proper use of complementary feed and feed materials containing additives in excess of the maximum levels fixed for complete feed shall state the maximum quantity:
> —
> in grams or kilograms or units of volume of complementary feed and feed materials per animal per day, or
> —
> percentage of the daily ration, or
> —
> per kilo of complete feed or percentage in complete feed,
> in order to ensure that the respective maximum contents of feed additives in the daily ration are complied with.

sv:

> I instruktionerna för korrekt användning av kompletteringsfoder och foderråvor som innehåller mer tillsatser än de högsta tillåtna nivåerna för helfoder ska den högsta tillåtna mängden anges
> — i gram eller kilo eller volymenhet för kompletteringsfoder och foderråvaror per djur och dag, eller
> — som en procentandel av dagsbehovet, eller
> — per kilo för helfoder eller som en procentandel av helfoder,
> i syfte att säkerställa att gällande högsta tillåtna andel fodertillsatser av dagsbehovet blir tillgodosett.

da:

> I brugsanvisningen for tilskudsfoder og fodermidler, der indeholder tilsætningsstoffer i mængder, der overstiger de fastsatte maksimumsgrænser for fuldfoder, angives den maksimale mængde
> — i gram eller kilogram eller volumenenheder tilskudsfoder og fodermidler pr. dyr pr. dag eller
> — i procentdel af den daglige ration eller
> — pr. kg fuldfoder eller procentdel i fuldfoder
> for at sikre, at den pågældende maksimumsgrænse for fodertilsætningsstoffer i den daglige ration overholdes.

fi:

> Sellaisen täydennysrehun ja rehuaineiden, jotka sisältävät lisäaineita yli täysrehulle vahvistettujen enimmäispitoisuuksien, käyttöohjeissa on ilmoitettava suurin sallittu määrä
> — grammoina tai kilogrammoina tai tilavuusyksikköinä täydennysrehua ja rehuainetta eläintä kohti päivässä, tai
> — prosenttiosuutena päiväannoksesta, tai
> — kilogrammassa täysrehua tai prosenttiosuutena täysrehussa,
> jotta varmistetaan, että noudatetaan rehun lisäaineiden enimmäispitoisuuksia päiväannoksesta.

de:

> Bei den Hinweisen für eine ordnungsgemäße Verwendung von Ergänzungsfuttermitteln und Einzelfuttermitteln, die einen höheren Gehalt an Futtermittelzusatzstoffen aufweisen als die für Alleinfuttermittel festgelegten Höchstgehalte, wird die Höchstmenge
> —
> in Gramm oder Kilogramm oder Volumeneinheit Ergänzungsfuttermittel und Einzelfuttermittel je Tier je Tag oder
> —
> als Prozentanteil der täglichen Ration oder
> —
> je Kilogramm Alleinfuttermittel oder als Prozentanteil von Alleinfuttermittel
> angegeben, um sicherzustellen, dass der jeweilige Höchstgehalt an Futtermittelzusatzstoffen in der täglichen Ration eingehalten wird.

### EU.767.PET_FOOD_CONTACT (Art. 19)

**Art. 19, lead-in**

en:

> On the label of pet food a free telephone number or other appropriate means of communication shall be indicated in order to allow the purchaser to obtain information in addition to the mandatory particulars on:

sv:

> På etiketten till sällskapsdjursfoder ska ett gratistelefonnummer eller andra lämpliga kommunikationssätt anges som köparen kan använda för att, utöver de obligatoriska uppgifterna, få information om

da:

> På etiketten til foder til selskabsdyr skal der være angivet et frikaldsnummer eller anden passende kommunikationsform, hvor køberen kan indhente oplysninger ud over de obligatoriske oplysninger vedrørende:

fi:

> Lemmikkieläinten ruuan etiketissä on ilmoitettava maksuton puhelinnumero tai muu yhteydenottokeino, josta ostaja saa seuraavat pakollisiin merkintöihin kuulumattomat tiedot:

de:

> Auf dem Etikett von Heimtierfuttermitteln ist eine kostenfreie Telefonnummer oder ein anderes geeignetes Kommunikationsmittel anzugeben, damit der Käufer neben den vorgeschriebenen Angaben zusätzliche Informationen erhalten kann über

**Art. 19(a)**

en:

> the feed additives contained in the pet food; and

sv:

> eventuella fodertillsatser i fodret,

da:

> de fodertilsætningsstoffer, som foderet til selskabsdyr indeholder

fi:

> lemmikkieläinten ruokaan lisätyt rehun lisäaineet, ja

de:

> die in dem Heimtierfuttermittel enthaltenen Futtermittelzusatzstoffe und

**Art. 19(b)**

en:

> the feed materials contained therein that are designated by category as referred to in Article 17(2)(c).

sv:

> de foderråvaror som ingår, och som betecknas med kategori enligt artikel 17.2 c.

da:

> de fodermidler, der indgår heri, og som er nævnt efter kategori, jf. artikel 17, stk. 2, litra c).

fi:

> ne lisätyt rehuaineet, joista on käytetty 17 artiklan 2 kohdan c alakohdassa tarkoitettua ryhmän nimeä.

de:

> die enthaltenen Einzelfuttermittel, soweit deren Kategorie gemäß Artikel 17 Absatz 2 Buchstabe c angegeben ist.

### EU.767.EMPHASIS_PERCENTAGE (Art. 17(2)(a))

**Art. 17(2)(a)**

en:

> the name and percentage by weight of a feed material shall be indicated if its presence is emphasised on the labelling in words, pictures or graphics;

sv:

> En foderråvaras namn och viktprocent ska anges om dess förekomst betonas i märkningen genom ord, bild eller grafik.

da:

> Navnet på og vægtprocenten for et fodermiddel skal angives, hvis indholdet af det pågældende fodermiddel er fremhævet i mærkningen med tekst, billeder eller grafik.

fi:

> rehuaineen nimi ja painoprosentti on ilmoitettava, jos sen esiintymistä korostetaan merkinnöissä sanoin, kuvin tai graafisin merkein;

de:

> Die Bezeichnung und der Gewichtsprozentsatz eines Einzelfuttermittels sind anzugeben, sofern sein Vorhandensein durch die Kennzeichnung in Worten, Bildern oder Grafiken betont ist;

### EU.767.LANGUAGE (Art. 14(1))

**Art. 14(1)**

en:

> The mandatory labelling particulars shall be given in their entirety in a prominent place on the packaging, the container, on a label attached thereto or on the accompanying document provided for in Article 11(2), in a conspicuous, clearly legible and indelible manner, in the official language or at least one of the official languages of the Member State or region in which it is placed on the market.

sv:

> De obligatoriska märkningsuppgifterna ska samtliga vara tydligt placerade på förpackningen, behållaren, på en etikett som fästs därpå eller på det medföljande dokument som avses i artikel 11.2 på ett synligt, tydligt läsbart och outplånligt sätt på det officiella språket eller ett av de officiella språken i den medlemsstat eller den region där fodret släpps ut på marknaden.

da:

> De obligatoriske mærkningsoplysninger skal gives i deres helhed på et fremtrædende sted på emballagen, beholderen, en dertil fæstnet etiket eller i ledsagedokumentet, jf. artikel 11, stk. 2, idet de skal være iøjnefaldende og let læselige og ikke må kunne slettes, og idet de gives på det officielle sprog eller mindst et af de officielle sprog i den medlemsstat eller region, hvor foderet markedsføres.

fi:

> Pakolliset merkintätiedot kokonaisuudessaan on esitettävä näkyvästi, selvästi ja pysyvästi helposti havaittavassa paikassa pakkauksessa, säiliössä, pakkaukseen tai säiliöön kiinnitetyssä etiketissä tai 11 artiklan 2 kohdan mukaisessa saateasiakirjassa vähintään yhdellä sen jäsenvaltion tai alueen virallisella kielellä, jossa rehu saatetaan markkinoille.

de:

> Die vorgeschriebenen Kennzeichnungsangaben sind vollständig an auffälliger Stelle auf der Verpackung, dem Behältnis, auf einem daran angebrachten Etikett oder auf dem beigefügten Papier gemäß Artikel 11 Absatz 2 in deutlich sichtbarer, gut lesbarer und unauslöschlicher Weise in der Amtssprache oder mindestens einer der Amtssprachen des Mitgliedstaats oder der Region anzubringen, in dem/der das Futtermittel in den Verkehr gebracht wird.
