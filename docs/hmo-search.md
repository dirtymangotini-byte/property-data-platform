# HMO search: terms, criteria files and licensing traps

For the HMO hunt: **(a) London, near Tube stations**, and **(b) Southend-on-Sea,
near the hospital**, for hospital staff tenants. No budget is assumed.

Checked on **11 December 2026**. Council rules change — re-check the linked page
before you rely on it.

## 1. How to run the searches

```bash
python -m rightmove hunt --criteria criteria/hmo-merton-existing.yaml --out reports/hmo
python -m rightmove hunt --criteria criteria/hmo-merton-conversion.yaml --out reports/hmo
python -m rightmove hunt --criteria criteria/hmo-south-london-existing.yaml --out reports/hmo
python -m rightmove hunt --criteria criteria/hmo-south-london-conversion.yaml --out reports/hmo
python -m rightmove hunt --criteria criteria/hmo-southend-existing.yaml --out reports/hmo
python -m rightmove hunt --criteria criteria/hmo-southend-hospital.yaml --out reports/hmo
```

Same format and command as `search_criteria.yaml`; add `--json` if you want
machine-readable output. Reports land in `reports/hmo/`. The daily schedule is
untouched: `.github/workflows/hunt.yml` still runs only `search_criteria.yaml`.

| File | What it finds | 5+ bed / 4+ bed on 11 Dec 2026 |
| --- | --- | --- |
| `hmo-merton-existing.yaml` | Existing HMO houses for sale: SM4, SW19, CR4, whole borough | 12 / 133 / 10 / 210 |
| `hmo-merton-conversion.yaml` | 4+ bedroom houses to convert: SM4, SW19, CR4 | 59 / 234 / 81 |
| `hmo-south-london-existing.yaml` | Existing HMOs: Tooting Broadway SW17, Balham SW12, Elephant & Castle SE1 | 46 / 42 / 7 |
| `hmo-south-london-conversion.yaml` | 4+ bedroom houses near those stations | 126 / 83 / 20 |
| `hmo-southend-existing.yaml` | Existing HMOs: Southend-on-Sea, Westcliff SS0 | 46 / 38 |
| `hmo-southend-hospital.yaml` | 4+ bedroom houses near the hospital: SS0, Prittlewell, SS1 | 133 / 20 / 119 |

Those counts are before the HMO keyword filter. They show the size of the
market, not how many are HMO-ready.

First real run (Morden SM4 search): 12 listings seen, 2 kept as HMOs —
Maycross Avenue, 8 bed, £900,000 (licensed HMO) and Neath Gardens, 5 bed,
£550,000. The other 10 were ordinary family houses, which is the point.

## 2. Search terms that actually surface HMO stock

Rightmove has **no HMO property type**, and its `keywords=` parameter is a
*ranking* signal, not a filter: matching listings go to the top and the rest
stay below ([Rightmove keyword sort](https://faq.rightmove.co.uk/support/solutions/articles/7000048756-keyword-sort)).

Ranking also needs the right sort. It only happens with **`sortType=18`** (the
keyword-match sort); the default `sortType=6` is newest-first and ignores the
keyword. Measured on the Morden search on 11 December 2026: with `sortType=18`
the two HMOs (Maycross Avenue, Neath Gardens) come first and the page says
"Prioritising properties with: hmo"; with `sortType=6` they sit fifth and
sixth. With `max_pages` set low that difference decides what the run ever sees.

So each criteria file does two things: `keywords=hmo` **plus `sortType=18`** in
the URL move HMOs up, and `must_have_keywords: ["hmo"]` drops every listing
whose text does not say HMO. The loader keeps the URL's sort (a search URL's
`sortType` is read and re-used); you can also set `sort_type: 18` in the YAML
to override it.

**Rightmove** (verified 11 Dec 2026). Add `&keywords=hmo` and 5+ bedrooms:

| Area | URL | Result |
| --- | --- | --- |
| Morden SM4 | `https://www.rightmove.co.uk/property-for-sale/SM4/5-bed-houses.html?keywords=hmo` | 12 listings |
| Wimbledon SW19 | `https://www.rightmove.co.uk/property-for-sale/SW19/5-bed-houses.html?keywords=hmo` | 133 listings |
| Streatham SW16 | `https://www.rightmove.co.uk/property-for-sale/SW16/5-bed-houses.html?keywords=hmo&sortType=18` | 11-bed HMO, Stanthorpe Road, £2,100,000; 5-bed HMO, Rowan Crescent, £575,000 |
| Southend | `https://www.rightmove.co.uk/property-for-sale/Southend-on-Sea.html?minBedrooms=5&keywords=hmo` | 46 listings, e.g. Clifftown Parade £700,000 (5 bed) |
| Commercial (HMOs often here) | `https://www.rightmove.co.uk/commercial-property-for-sale/London-87490.html` | Cedar Road NW2, 6-bed HMO, £1,495,000 |

`search.html?searchLocation=...` does not work with a keyword — it tries to
geocode the word "hmo". Use `find.html?locationIdentifier=...` or the plain
address URL.

**OnTheMarket** — its keyword box really filters:
`https://www.onthemarket.com/for-sale/property/southend-on-sea/?keywords=HMO`
(every result tagged HMO, e.g. St Anns Road SS2, £400,000, 5-bed licensed HMO,
£35,220 pa). London: `.../for-sale/property/london/?keywords=HMO`.

**Zoopla** — keyword search exists in the Filters box, but a `?keywords=` URL
could not be confirmed (Zoopla returns 403 to automated fetches). Bedroom URLs
do work: `https://www.zoopla.co.uk/for-sale/property/5-bedrooms/southend-on-sea/`.

**HMO-only and investment portals** — [HMO X](https://properties.hmox.co.uk/property-search),
[HMO X auctions](https://auctions.hmox.co.uk/search), [HMOsales](https://www.hmosales.com/hmo-property-for-sale),
[hmoforsale.uk](https://hmoforsale.uk/), [Property Auctions HMO list](https://propertyauctions.io/hmo-properties-for-sale),
[The Landlord Link](https://www.thelandlordlink.co.uk/search). SpareRoom and
OpenRent are rentals only — good for rent evidence, not for buying.

**Auctions** — no auctioneer has an HMO filter; search the catalogue text for
"HMO", "multi-let", "bedsits". [Auction House London](https://auctionhouselondon.co.uk/current-auction)
is the main London/Essex source (e.g. 84 North Circular Road NW10, 5-bed HMO,
guide £200,000). Also [Allsop](https://www.allsop.co.uk/property-search),
[Savills](https://auctions.savills.co.uk/), [Eddisons](https://btgeddisonspropertyauctions.com/properties),
[iamsold](https://www.iamsold.co.uk/available-properties/), and
[Hair & Son](https://hairandson.co.uk/) in Southend.

**Local agents with HMO stock**

* Morden: [Barnard Marcus Morden](https://www.barnardmarcus.co.uk/estate-agents/morden/sales)
  (8-bed HMO, Maycross Avenue, offers over £900,000),
  [Goodfellows investment](https://www.goodfellows.co.uk/investment-properties-for-sale/mitcham-area)
  (licensed HMO, Worcester Close CR4, £580,000), Hawes & Co, Ellisons.
* Southend: [Gilbert & Rose](https://gilbertandrose.co.uk/) (St Anns Road £400,000,
  Toledo Road £470,000), [Chiddicks Homes](https://chiddickshomes.co.uk/sales)
  (Gordon Road SS1, 6-bed, £450,000), Peak Property, Hopson Property Management.

**Business transfer sites** — [BusinessesForSale](https://uk.businessesforsale.com/uk/search/investment-opportunities-for-sale)
and [Rightbiz](https://www.rightbiz.co.uk/search/?sector=businesses&location=uk)
carry HMOs as investment stock. Use the keyword box; Rightbiz ignored a
`keywords=` URL parameter when tested.

## 3. Licensing and planning traps

**Mandatory licence** at **5+ occupants forming 2+ households** sharing a
kitchen, bathroom or toilet, in any size of building since 1 October 2018.
[gov.uk guidance](https://www.gov.uk/government/publications/houses-in-multiple-occupation-and-residential-property-licensing-reform-guidance-for-local-housing-authorities/houses-in-multiple-occupation-and-residential-property-licensing-reform-guidance-for-local-housing-authorities).
Count people, not bedrooms: a 4-bedroom house with a converted reception room
can need a licence. A small HMO (C4) is 3–6 people; above that it is a large HMO.

**Article 4 — the main trap.** It removes the permitted development right to
turn a house (C3) into a small HMO (C4). If it applies, the conversion needs
planning permission.

| Borough | C3 → C4 Article 4? | From | Source |
| --- | --- | --- | --- |
| **Merton** | Yes, whole borough (7 wards, then all 13) | 17 Nov 2022 / 24 Mar 2026 | [Merton](https://www.merton.gov.uk/planning-and-buildings/planning/permitted-development-and-prior-approval/article-4) |
| **Sutton** | Yes, whole borough | 22 Feb 2025 | [Sutton](https://www.sutton.gov.uk/planning-and-building/planning/planning-policy/article-4-directions) |
| **Croydon** | Yes, whole borough | 28 Jan 2020 | [Croydon](https://www.croydon.gov.uk/planning-and-regeneration/planning-policy/article-4-directions/small-house-multiple-occupation-hmo-conversions) |
| **Wandsworth** | **No** | — | [Wandsworth](https://www.wandsworth.gov.uk/article4) |
| **Lambeth** | Part only: two Streatham wards | 11 Aug 2025 | [Lambeth](https://www.lambeth.gov.uk/planning-building-control/planning-policy-guidance/article-4-directions) |
| **Kingston upon Thames** | Not yet (approved 18 Nov 2026, made late Jan 2027) | — | [Kingston](https://www.kingston.gov.uk/planning-and-building-control/planning-policy/article-4-directions/article-4-direction-houses-multiple-occupation-hmos) |
| **Richmond upon Thames** | **No** | — | [Richmond](https://www.richmond.gov.uk/article_4_directions) |

So: in **Merton** (Morden, Wimbledon, Colliers Wood) buy an existing licensed
HMO, or budget for a planning application. In **Wandsworth** (Tooting Broadway,
Balham) a 3–6 person HMO is still permitted development. Check every other
borough on its own council page.

**Southend-on-Sea** — no Article 4 in force (the emerging Local Plan only says
one "is being pursued"), and **no additional licensing**; mandatory licensing
only. The selective licensing scheme **expired on 30 November 2026** (part of
Milton, Kursaal, Victoria and Chalkwell wards); a replacement is proposed from
1 April 2027. [Southend HMOs](https://www.southend.gov.uk/hmo),
[Cabinet report](https://southend.moderngov.co.uk/documents/s69906/HMO%20Cabinet%20Report%20Jan%202026%20Rev2.pdf).

**Minimum room sizes** (statute — cannot be set lower locally): 1 person over
10 → **6.51 m²**, 2 people over 10 → **10.22 m²**, child under 10 → 4.64 m²,
never under 4.64 m². Measured where the ceiling is over 1.5 m; other rooms
cannot make up a shortfall.
[2018 Regulations reg. 2](https://www.legislation.gov.uk/uksi/2018/616/regulation/2).

On top of that: **Merton** needs 10.22 m² for a single room with a shared
kitchen only, one bathroom per 5 occupants, a bathroom no more than one floor
away ([Merton standards](https://www.merton.gov.uk/sites/default/files/2026-06/HMO%20Amenity%20Standards.pdf)).
**Southend** uses the Essex standards: 6.51 m² for one person with shared
kitchen/dining/living, 8.5 m² without a living room, kitchen 7 m² up to 5
occupants ([Essex HMO standards](https://www.southend.gov.uk/downloads/file/5866/essex-hmo-amenity-standards)).
**Wandsworth**: one bathroom, WC and basin per 5 occupants
([Wandsworth](https://www.wandsworth.gov.uk/media/xrbhx3jj/hmo_minimum_standards.pdf)).

**Licence fees**: Merton £2,142.78 for 5 rooms ([fees](https://www.merton.gov.uk/council-tax-benefits-and-housing/private-housing/licensing/fees));
Sutton £319.40 per letting; Croydon £295 per habitable room, max £5,907;
Wandsworth £1,711 for a 3-bed HMO, £1,827 for 5 bedrooms; Southend £1,300 for
5 lettings plus £120 per extra letting ([Southend](https://www.southend.gov.uk/HMOlicence)).
Excludes building work, fire safety and planning.

## 4. Which stations and why

| Station | Zone / line | To Bank | Borough | Average price | Why |
| --- | --- | --- | --- | --- | --- |
| **Morden** | 4, Northern terminus | **28 min** | Merton | £614,000 | Terminus (a seat), Merton College, cheapest. Article 4 applies. |
| **South Wimbledon** | 3/4, Northern | **26 min** | Merton | £614,000 | Wimbledon town centre, Nelson Health Centre. Article 4 applies. |
| **Colliers Wood** | 3, Northern | **24 min** | Merton | £614,000 | 101 predicted HMOs; 2 stops to St George's. Article 4 since 2022. |
| **Tooting Broadway** | 3, Northern | **22 min** | Wandsworth | £694,000 | **St George's Hospital, 10,000+ staff**, 93 licensed HMOs — highest in Wandsworth. No Article 4. |
| **Balham** | 3, Northern + rail | **19 min** | Wandsworth | £694,000 | 2 stops to St George's, National Rail to Victoria. No Article 4. |
| **Wimbledon** | 3, District / SWR | ~30 min | Merton | £614,000 | SWR 15–19 min to Waterloo, tram. Article 4 applies. |
| **Elephant & Castle** | 1/2, Northern/Bakerloo | **5 min** | Southwark | £559,000 | London South Bank University on the doorstep. |

Sources: [TfL Northern line timetable](https://tfl.gov.uk/tube/timetable/northern),
[ONS Merton](https://www.ons.gov.uk/visualisations/housingpriceslocal/E09000024),
[ONS Wandsworth](https://www.ons.gov.uk/visualisations/housingpriceslocal/E09000032),
[Merton HMO evidence](https://www.merton.gov.uk/system/files/Metastreet%20LBM%20PRS%20report.pdf),
[Wandsworth HMO data](https://democracy.wandsworth.gov.uk/documents/s106290/23-278%20Appendix%20A%20Housing%20Stressor%20Report.pdf),
[St George's](https://www.stgeorges.nhs.uk/about).

In short: **Tooting Broadway and Colliers Wood** have the strongest evidence of
HMO supply plus a big employer. **Morden and South Wimbledon** are the best
price against commute, but need a licence or planning. **Balham and Elephant &
Castle** commute best with less HMO evidence.

## 5. Southend: hospital and staff demand

* **Hospital:** Southend University Hospital, Prittlewell Chase, Westcliff-on-Sea,
  SS0 0RY, part of **Mid and South Essex NHS Foundation Trust**
  ([trust page](https://www.mse.nhs.uk/southend-hospital)).
* **Nearest station:** **Prittlewell**, about **1.1 miles** (20–27 minute walk or
  a short bus), direct to Southend Victoria and Liverpool Street
  ([access guide](https://www.accessable.co.uk/mid-and-south-essex-nhs-foundation-trust/southend-university-hospital/access-guides/southend-university-hospital-getting-to-and-getting-around-the-hospital)).
  Southend Victoria (Greater Anglia) and Southend Central (c2c) are about
  1.5–2 miles away, with buses to the hospital.
* **To London:** Liverpool Street → Prittlewell 53 minutes fastest; → Southend
  Victoria 57 minutes; Fenchurch Street → Southend Central 55–60 minutes.
* **Prices:** average house price **£328,000**, average private rent
  **£1,326/month** (Oct 2026, +5.2% year on year)
  ([ONS Southend](https://www.ons.gov.uk/visualisations/housingpriceslocal/E06000033)).

Staff demand:

* About 16,000 staff, **over 80% live locally** — local renting, not London
  commuting ([trust strategy](https://www.mse.nhs.uk/download/mid-and-south-essex-nhs-foundation-trust-10year-strate.pdf?ver=44378)).
* Trust-reported **vacancy rate 8.5%** for 2025/26; temporary staff cost
  £9.571m; agency shifts across wards, theatres and critical care
  ([annual report](https://www.mse.nhs.uk/download/mid-and-south-essex-nhs-foundation-trust-annual-report-.pdf?ver=54998),
  [agency work at the trust](https://www.medacs.com/key-client-opportunities/nurses-and-midwives/working-as-an-agency-nurse-at-mid-and-south-essex-nhs-foundation-trust-with-medacs-healthcare)).
* The council's key worker study records NHS staff needing short-term rented
  housing arranged by the employer
  ([study](https://www.southend.gov.uk/downloads/file/1632/southend-key-worker-housing-study-pdf)).

Not verified: no Southend-specific trust statement on staff accommodation
exists. The trust's residential scheme is at Broomfield Hospital in Chelmsford.
Treat "hospital staff will rent here" as an inference from the workforce
numbers, not a promise.

## 6. What to check on each listing

1. Is it already an HMO? Look for a licence number, "HMO licence", "multi-let".
2. Occupants, not bedrooms — the licence starts at 5 people.
3. Room sizes against 6.51 m² and 10.22 m²; the report shows floor-plan rooms
   where they could be read.
4. Article 4: in Merton, Sutton and Croydon a conversion needs permission.
5. Kitchen per 5 occupants, one bathroom per 5, bathroom within one floor.
6. Fire safety: alarms, fire doors, protected escape route — price it before
   offering.
