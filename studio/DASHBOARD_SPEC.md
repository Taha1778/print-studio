# Print Studio dashboard

The dashboard opens like a dimly lit print studio. A graphite background surrounds smoke glass panels with fine borders. Warm white text stays readable on every surface. A soft sage accent identifies the main action. Use tabular numerals and quiet dividers for accounts and transactions.

## Screen and behavior

| Component | What the owner sees | What it does |
|---|---|---|
| Header | Business overview, workbook status, refresh | Refresh reads the workbook on disk and shows an offline state if unavailable. |
| AI entry composer | Full width panel immediately below the header, with a multiline prompt and Draft entry button | Accepts one transaction description. Shows configuration status and waits for the draft before offering approval. |
| Review | Destination ledger and suggested values | Approval writes one row. Edit request returns to the original text. While saving, prevent repeat approvals. |
| Financial figures | Revenue, gross and net profit, cash, receivables, payables and inventory | Show saved Excel figures in EGP. Unavailable values display a dash. |
| Performance | Monthly revenue and net profit with a legend | Plot numeric values only, including negative profit. Leave gaps for missing or invalid figures. |
| Owner equity | Closing equity and recent owner movements | Read closing equity from Equity Statement. Open the Capital & Loans form for a new movement. |
| Workbook tables | Ledger tabs and a scrollable table | New entry is enabled for input ledgers. Calculated reports are read only. When a filtered lookup has no match, explain how to add a first record. |
| Filament registration | A clear Add new filament action on the Filament Inventory page | Register a new SKU and its first Opening or Purchase movement as one workbook save. Expand the named SKU list, preserve summary formulas, and reject duplicate SKU names. Later transactions use the normal movement form. |
| First time customer or supplier | Short guidance in the entry form | Names are entered as ordinary text in Sales or Costs & Bills. Link payments and receipts with exact existing bill or invoice IDs; never invent IDs. |
| Antigravity role | `AGY_ROLE_PROMPT.md` loaded into each AI draft | Draft one transaction from the workbook's live input schema and exact dropdowns/references. No file or tool access. The owner reviews and approves every saved row. |

On a narrow screen, stack the assistant controls and summary panels. Keep the ledger horizontally scrollable and give keyboard focus a visible outline. Keep approval separate from generating a draft.

## Interface implementation

Each destination has its own hash URL and visible page content. Overview holds the AI composer and headline figures. Charts holds monthly performance. Filament Inventory groups saved stock balances and the movement register. Supplier Dues opens AP Aging first, with bills and payments alongside it. Money In separates the income statement, invoices, receipts and receivables. Orders & IDs groups job costing, sales and receipt records. Ledger pages have a case-insensitive search for the selected table.

The right navigation rail remembers whether it is expanded. An active glass highlight slides to the selected page. On phones the rail moves to the bottom. Reduced-motion settings turn off the transitions.

- Glass and responsive layout. Use a graphite backdrop with muted sage and amber lighting, translucent 16px blur panels, and a solid fallback. At phone widths, move navigation to the bottom and stack the composer controls.
- Page structure. Anchor navigation to Overview, AI assistant, Owner equity, and Workbook tables. Put the AI composer immediately after the header. Make the ledger scroll region keyboard accessible and give the entry and review dialogs accessible titles.
- Interaction. Keep the active ledger visibly selected and expose its selected state to assistive technology. Keep both draft generation and workbook approval as separate actions.
