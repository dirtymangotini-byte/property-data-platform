# Flip search — London and Southend-on-Sea

Buy, refurbish, resell. Two ready-to-run searches for `rightmove hunt`, and the
research behind them.

This is research, not advice. Prices and tax rules change. Check every number
with a solicitor or accountant before you buy.

## Run it

```bash
python -m rightmove hunt --criteria search_criteria_flip_london.yaml   --out reports/london
python -m rightmove hunt --criteria search_criteria_flip_southend.yaml --out reports/southend
```

Use one `--out` folder per area, or the reports overwrite each other. The
database is shared (`data/rightmove.sqlite3`), so a listing seen twice is read
once.

The first run is slow: it reads the page of every listing it finds. Later runs
report only new listings, price cuts and status changes, and are much faster.

Do not use `--no-details` for a real hunt. The keyword filter needs the
listing's description, and the search card does not carry one. A smoke run of
the SS2 search on 11 December 2026 found 24 listings: 0 matched without detail
pages, 6 matched with them.

---

## 1. What actually signals a flip

Six things. None of them is proof of a bargain: each one is a reason to read the
legal pack and the survey.

| Signal | Words that find it | Where it works |
| --- | --- | --- |
| Tired or dated interior | `modernisation`, `updating`, `refurbishment`, `dated` | Any portal keyword box |
| Probate or executor sale | `probate`, `executor sale`, `grant of probate` | Keyword box; rare in adverts |
| Short lease | `short lease`, `lease extension`, `cash buyers only` | Keyword box; check years left |
| Cash buyers only | `cash buyers` | Keyword box |
| Auction lot | `auction`, `for sale by auction` | Rightmove/Zoopla/OnTheMarket auction filter |
| Repossession | `repossession`, `repossessed`, `fixed charge` | Mostly auction catalogues |

The two phrases that do most of the work are **"requires modernisation"** and
**"in need of modernisation"**. After that: **"in need of updating"**,
**"refurbishment project"**, **"cash buyers only"**, **"no onward chain"**.

### What the portals really offer

* **Rightmove has an auction filter.** It is a separate results page, for example
  [Southend-on-Sea auction lots](https://www.rightmove.co.uk/property-for-sale/Southend-On-Sea/auction.html)
  and [London auction lots](https://www.rightmove.co.uk/property-for-sale/London/auction.html)
  (both checked on 11 December 2026). A listing appears there when its
  description says "auction"
  ([Rightmove's explanation](https://customerfaq.rightmove.co.uk/support/solutions/articles/7000082864-how-does-a-property-show-under-the-rm-filters-)).
* **Rightmove has no filter for probate, refurbishment or investment.** The
  keyword box ranks matches; it does not remove the other listings
  ([Rightmove keyword help](https://faq.rightmove.co.uk/support/solutions/articles/7000048756-keyword-sort)).
  This is why the tool does its own filtering after it reads the page.
* **Zoopla** has an auction filter, a chain-free filter, a Keywords box (put
  phrases in quotes, put `-` in front of words to exclude them,
  [Zoopla help](https://help.zoopla.co.uk/hc/en-gb/articles/360006065138)) and
  advertises a fixer-upper filter. Auction page:
  [Southend](https://www.zoopla.co.uk/for-sale/property/auction/southend-on-sea).
* **OnTheMarket** has an auction area ([onthemarket.com/auction](https://www.onthemarket.com/auction))
  and a keyword box. No refurbishment or probate filter.
* **EIG Property Auctions** indexes almost every UK auction
  ([search](https://www.eigpropertyauctions.co.uk/search/detailed),
  [future auction dates](https://www.eigpropertyauctions.co.uk/search/future-auctions)).
  Draw a map round SS0–SS9 and round south London. This is the fastest way to
  see auction stock.

### Real examples, checked on 11 December 2026

All on Rightmove. A sold or archived one still tells you the level.

| Listing | Price | What it shows |
| --- | --- | --- |
| [Rutland Drive, Morden SM4](https://www.rightmove.co.uk/properties/93938304) | £475,000 | 3-bed terrace, 84 m², "requiring refurbishment", no chain, still available |
| [Tudor Drive, Morden SM4](https://www.rightmove.co.uk/properties/92890899) | £475,000 | 3-bed terrace, 100 m², "unmodernised", sold STC — a comparable |
| [South Crescent, Southend SS2](https://www.rightmove.co.uk/properties/93634425) | £250,000 | 4-bed chalet bungalow, "extensive modernisation required", sold STC |
| [Jones Close, Southend SS2](https://www.rightmove.co.uk/properties/93997473) | £190,000 | 3-bed terrace, cash buyers, full refurb, non-standard construction |
| [Kensington Road, Southend](https://www.rightmove.co.uk/properties/93815346) | £210,000 | 1-bed ground-floor flat, "requires modernisation", near Southend East station |
| [75 Compton Avenue, London E6](https://www.rightmove.co.uk/properties/95686347) | £325,000 | 3-bed terrace, "dated decorative order in need of updating", auction |
| [Landseer House, Frampton Street NW8](https://www.rightmove.co.uk/properties/95357883) | £272,000 | 3-bed flat, cash buyers, probate, online auction |

Non-standard construction (Jones Close) is the one to be careful with: many
lenders will not lend on it, and insurance costs more. It is cheap for that
reason.

---

## 2. Beyond Rightmove: auction houses

Dates read from each firm's own calendar on 11 December 2026. They change. Open
the calendar before you plan a day out.

| House | Covers | Next dates | Calendar |
| --- | --- | --- | --- |
| Auction House London | London and Essex, heavy Southend/Westcliff stock | 20 Jan 2027, 3–4 Feb 2027, 3–4 Mar 2027 | [future auctions](https://auctionhouselondon.co.uk/future-auctions) |
| Allsop | National, London rooms | 17 Dec 2026, 28 Jan, 10 Feb, 25 Feb, 18 Mar 2027 | [dates](https://www.allsop.co.uk/auctions/future-auction-dates) |
| Savills | National, London | 26 Jan, 9 Feb, 23 Feb, 16 Mar, 6 Apr 2027 | [auctions](https://www.savills.co.uk/auctions) |
| Dedman Gray | Southend and Thorpe Bay base, all Essex | 25 Feb 2027 | [auction](https://www.dedmangray.co.uk/auction) |
| Auction House Essex | Essex, incl. Southend | 9 Dec 2026 has passed; next Essex date not published | [Essex](https://www.auctionhouse.co.uk/essex) |
| McHugh & Co | London, lots of probate and investment stock | 10 Feb, 24 Mar 2027 (not checked here) | [dates](https://www.mchughandco.com/future-auction-dates) |
| Strettons | London and the M25, receivership and probate | mid-Dec 2026, then TBC (not checked here) | [dates](https://www.strettons.co.uk/auctions/future-auctions) |
| Barnard Marcus | National, London ballroom, Essex lots | 15 Dec 2026, 2 Feb 2027 (not checked here) | [dates](https://www.barnardmarcusauctions.co.uk/auctions/upcoming) |
| Clive Emson | Essex, Kent, Sussex | 15 Dec 2026, 10 Feb 2027 (not checked here) | [dates](https://www.cliveemson.co.uk/future/auction-dates) |
| Hair & Son | Southend and south Essex | 11 Mar 2027 advertised (not checked here) | [dates](https://hairandson.co.uk/upcoming-auctions) |
| Goldings | Essex incl. Southend, Suffolk, Norfolk | 2027 dates not published (not checked here) | [next auction](https://www.goldingsauctions.co.uk/auctions/next-auction/) |
| Probate.Auction | London, probate and private sellers | 27 Jan 2027 (not checked here) | [calendar](https://probate.auction/auctions/) |

Auction is small: about **0.5% of all sales** in Southend. It is also where the
discount is. Southend auction lots sold at a median **21% below open market
value**, and 22% below for poor condition
([propertyauctions.io](https://propertyauctions.io/locations/southend-on-sea)).

Add the buyer's fees to every bid: roughly £1,500–£2,200 including VAT at the
London houses, plus a 10% deposit on the day. The fee is per lot. Read it in the
legal pack, not on the website.

### What a probate agent adds

Probate and investment agents sell before probate is granted, and they sell
quietly. Two ways in without a relationship:

1. Ask five local agents in Morden and five in Southend to put you on their
   "probate and executor" list. That is where the unmodernised stock appears
   first.
2. Watch the auction probate lots. They are the same stock, with a date.

---

## 3. The money

### What things cost and sell for

| | Morden / SM4 | Southend-on-Sea |
| --- | --- | --- |
| 3-bed sold, average | £561,456 | £428,734 |
| Terraced sold, average | £524,242 (SM4) | £302,198 (SS2), £305,250 (SS3), £343,000 (SS0) |
| £ per m² | £5,800–£6,900 | £3,390–£4,810 (median £4,040) |
| Tired 3-bed asking | £475,000 for 84–100 m² | £290,000–£325,000 for 88–106 m² |
| Refurbished resale | £525,000–£550,000 | £350,000–£400,000 |
| Annual price change | Merton −1.6% | Southend +1.8% |

Sources: [GetAgent Morden](https://www.getagent.co.uk/area/morden),
[Zoopla SM4](https://www.zoopla.co.uk/house-prices/sm4),
[housemetric SM4](https://housemetric.co.uk/analysis/district/SM4/Morden),
[ONS Merton](https://www.ons.gov.uk/visualisations/housingpriceslocal/E09000024),
[GetAgent Southend](https://www.getagent.co.uk/area/southend-on-sea),
[Zoopla SS1](https://www.zoopla.co.uk/house-prices/ss1),
[propertyauctions Southend](https://propertyauctions.io/sold-prices/southend-on-sea),
[UK HPI, September 2026](https://www.gov.uk/government/statistics/uk-house-price-index-for-september-2026/uk-house-price-index-england-september-2026).

### Refurbishment cost

| Depth of work | £ per m² | 84–100 m² house |
| --- | --- | --- |
| Cosmetic refresh | £400–£900 | £35,000–£90,000 |
| Full refurb: rewire, replumb, heating, kitchen, bathroom | £1,000–£1,600 | £84,000–£160,000 |
| Back to brick | £1,800–£2,700 | £150,000–£250,000 |

Add **10%** contingency, and **20%** on pre-1950 stock. London work costs
**20–40% more** than the same job outside London.

Sources: [Checkatrade](https://www.checkatrade.com/blog/cost-guides/cost-renovating-house)
(a 3-bed full renovation averages £76,690 + VAT),
[BestBuilders](https://www.bestbuilders.co.uk/costs/house-renovation-cost-uk),
[AURA, London rates](https://aurahomes.co.uk/blog/renovation-cost-per-m2-london).

### Stamp duty, second home and company

An extra 5 percentage points applies to every band when you already own a home
([GOV.UK](https://www.gov.uk/guidance/stamp-duty-land-tax-buying-an-additional-residential-property)):

| Part of the price | Normal buyer | Additional dwelling |
| --- | --- | --- |
| Up to £125,000 | 0% | 5% |
| £125,001–£250,000 | 2% | 7% |
| £250,001–£925,000 | 5% | 10% |
| £925,001–£1,500,000 | 10% | 15% |
| Over £1,500,000 | 12% | 17% |

Same rates in 2026/27: the Budget on 28 October 2026 did not change them
([Annex A](https://www.gov.uk/government/publications/budget-2026-overview-of-tax-legislation-and-rates-ootlar/annex-a-rates-and-allowances)).

* Morden at £475,000: **£37,500**.
* Southend at £300,000: **£20,000**.
* Southend at £230,000: **£13,600**.

A **limited company pays the same 5% surcharge**. It pays a flat **17% of the
whole price** when it buys a dwelling worth more than £500,000
([GOV.UK](https://www.gov.uk/stamp-duty-land-tax/residential-property-rates)).
That hits a Morden purchase near £500,000. Stay under it, or use a different
structure.

Companies also pay **ATED** each year on dwellings worth over £500,000, with
relief for property held as trading stock. Claim the relief; do not ignore it
([GOV.UK](https://www.gov.uk/guidance/annual-tax-on-enveloped-dwellings-the-basics)).

### Tax on the profit

* A one-off sale can be a capital gain: **18% or 24%**, reported and paid within
  **60 days** of completion
  ([rates](https://www.gov.uk/guidance/capital-gains-tax-rates-and-allowances),
  [60-day rule](https://www.gov.uk/capital-gains-tax/reporting-and-paying-capital-gains-tax)).
* A repeat buy-refurbish-resell business is usually **trading**, so income tax
  (up to 45%) or corporation tax, not CGT. Refurbishing to sell for more is one
  of HMRC's badges of trade
  ([BIM20205](https://www.gov.uk/hmrc-internal-manuals/business-income-manual/bim20205)).
  Work the numbers at 40%, not 24%.
* **VAT at 5%** instead of 20% on renovating a home that has been empty for two
  years or more ([GOV.UK](https://www.gov.uk/guidance/vat-on-buildings-and-construction-notice-708)).
  That saves £15,000 on a £100,000 refurb. You must prove the empty period with
  council tax or utility records.
* A genuinely **mixed-use** building pays non-residential stamp duty: no 5%
  surcharge ([GOV.UK](https://www.gov.uk/stamp-duty-land-tax/nonresidential-and-mixed-rates)).
  A flat over a real shop can save more than £10,000. A wreck that can be
  repaired does not count.

### Does the deal work?

Our arithmetic, not a quote. Morden, 84 m² terrace, full refurb:

| Item | Amount |
| --- | --- |
| Buy | £475,000 |
| Stamp duty (additional) | £37,500 |
| Legal, survey | £3,500 |
| Refurb at £1,400–£2,000/m² | £118,000–£168,000 |
| Contingency 15% | £18,000–£25,000 |
| Holding costs, 6 months | £10,000 |
| Sale costs | £8,000 |
| **Total in** | **£670,000–£732,000** |
| Resale | £525,000–£550,000 |

That is a **loss of £120,000–£180,000**. At asking prices, Morden does not work.

Southend, 88 m² terrace, full refurb:

| Item | Amount |
| --- | --- |
| Buy | £300,000 |
| Stamp duty | £20,000 |
| Legal, survey | £2,500 |
| Refurb at £1,000–£1,600/m² | £88,000–£141,000 |
| Contingency 15% | £13,000–£21,000 |
| Holding costs, 6 months | £7,000 |
| Sale costs | £6,000 |
| **Total in** | **£437,000–£498,000** |
| Resale | £350,000–£400,000 |

Also a loss at asking price. A **light cosmetic refurb** (£35,000) at the same
buy is £371,000 against a £380,000 resale: thin, and one bad survey wipes it
out.

### So what does work?

The buy price decides it. This is the most you can pay and still break even:

| | Full refurb | Light refurb |
| --- | --- | --- |
| Morden, 84 m², resale £540,000 | **£340,000** | **£430,000** |
| Southend, 88 m², resale £380,000 | **£230,000** | **£300,000** |

Three ways to get there:

1. **Buy at auction.** Southend lots sell about 21% below open market. A £380,000
   house at £300,000, with a light refurb, leaves a real margin.
2. **Buy probate, with time.** No chain, and a seller who wants certainty.
3. **Add space.** In Morden, extending from 84 m² to 105 m² adds about £130,000 of
   value at £6,200/m². That is more profit than a better kitchen.

Do not pay asking price for a full refurb in either area at today's values.

### Selling: time and price

In Southend, a sale takes about **64 days** from listing to agreed, with an
average of **96.8% of the first asking price** and **38% of listings cut**
([homemove](https://homemove.com/estate-agents/southend-on-sea)). Budget six
months from offer to cash, and price at 96–97% of asking to sell.

---

## 4. Southend: where, and why

| Area | Postcode | Median | Verdict |
| --- | --- | --- | --- |
| Westcliff-on-Sea | SS0 | £315,000 (terraced £343,000) | **Best volume.** Deepest auction supply in the city (196 lots in 24 months), c2c to Fenchurch Street. Buy 3-bed freehold houses. Avoid the flats: 47% of sales, weakest exit. |
| Southchurch | SS1/SS2 | £340,000 | **Best growth.** +7% in a year and 5% above its 2023 peak. 1930s semis and terraces, family demand. |
| Prittlewell | SS2 | £330,000 | **Good.** Cheaper than Westcliff, fast Greater Anglia service, 75 auction lots in 24 months. |
| Shoeburyness | SS3 | £340,000 | **Good value.** Cheapest £/m² in the city, longest but still direct c2c run. |
| Southend central | SS1 | £324,000 | **Houses only.** The flat market is oversupplied. New-build at Better Queensway will compete. |
| Leigh-on-Sea | SS9 | £435,000 | **Only at the right price.** Highest £/m² in the city caps the uplift, and auction supply is thin. |
| Chalkwell | SS0/SS9 | £405,000 | **One-off projects.** Big Edwardian houses, low volume, slow exit. |
| Thorpe Bay | SS1 | £585,000 | **Not a flip area.** Prices still about 7% below their 2023 peak, and demand is thin. |

Sources: [propertyauctions Southend](https://propertyauctions.io/sold-prices/southend-on-sea),
[SS0](https://propertyauctions.io/sold-prices/ss0),
[Southchurch](https://propertyauctions.io/sold-prices/southchurch),
[Leigh](https://propertyauctions.io/sold-prices/leigh-on-sea),
[southendtoday](https://southendtoday.co.uk/southend-house-prices),
[housemetric](https://housemetric.co.uk/analysis/laua/Southend-on-Sea).

**Trains.** Chalkwell is fastest (42–52 minutes to Fenchurch Street), then
Southend Central (47–57 minutes)
([c2c](https://www.c2c-online.co.uk/stations-and-services/routes/southend-central-station-to-london-fenchurch-street-station)).
Southend Victoria runs to Liverpool Street in 57–72 minutes
([Greater Anglia](https://www.greateranglia.co.uk/train-times/london-liverpool-street-to-southend-victoria)).
Southend Airport station is 52 minutes from Liverpool Street. Buy near a station:
that is what the buyer of your refurbished house wants.

**Regeneration.** The council owns the £500m Better Queensway scheme outright
(phase 1: 481 homes) and approved an investment partnership in November 2026
([council](https://www.southend.gov.uk/news/article/3631/cabinet-approves-next-step-for-better-queens)).
The Local Plan puts 14,700 homes to 2045 and names Southend Central and Victoria
stations as strategic interchanges
([Local Plan](https://localplan.southend.gov.uk/)). That supports houses near
those stations. It is also more competition for SS1 flats.

---

## 5. What the criteria files do

`search_criteria_flip_london.yaml` — 6 searches:

1. 3–4 bed within 5 miles of SM4, "modernisation"
2. the same, "updating"
3. London-wide, "probate"
4. London-wide, "cash buyers"
5. London-wide, "auction"
6. London-wide, "refurbishment"

`search_criteria_flip_southend.yaml` — 8 searches:

1. SS0, SS1, SS2, SS3, one search each, 3–4 bed, "modernisation"
2. all SS postcodes within 7 miles, "updating"
3. "auction", "probate", "cash buyers"

Why it is built this way:

* **One phrase per search.** `must_have_keywords` is an AND list, so
  `[modernisation, updating]` would need both words in one advert. It never
  happens.
* **The keyword is a hard filter here, not a ranking.** The tool checks the
  title, features, description and address itself. That is the only way to
  remove the listings that merely mention the word.
* **Price ceilings are the observed asking price for tired stock**, not a target:
  £475,000 in London, £325,000 in Southend. Use the table in section 3 to decide
  what to offer.
* **Excluded:** shared ownership, retirement and sheltered housing, park homes,
  new builds, tenanted properties, part exchange and ground-rent investments.
  None of them is a refurbishment flip.
* **Southend is split by outcode** because the town is uneven. A single
  "Southend" search hides the difference between Westcliff and Thorpe Bay.

Change a number, re-run the same command. The search is the YAML file; nothing
else needs editing.

---

## 6. What we could not confirm

* **Auction dates move.** Only Auction House London, Allsop, Savills, Dedman Gray
  and the Rightmove auction pages were checked on 11 December 2026. The rows
  marked "not checked here" come from the firms' published calendars and should
  be confirmed before you travel.
* **No published "needs modernisation discount" index** exists for SM4 or
  SS0–SS3. The tired-versus-refurbished gaps above are our comparison of real
  asking prices against sold-price averages.
* **Ward-level prices** for Blenheim Park, Kursaal and Victoria are not
  published. Postcode data is used instead.
* **"Southend 500"** could not be found in any council or press source. The real
  scheme is Better Queensway.
* **Tax.** The rates are current for 2026/27, but your own position decides
  whether a flip is trading income or a capital gain. Ask an accountant before
  the first purchase, not after.
