# Print Studio accounting workbook guide

This guide describes every worksheet in the Drive workbook as inspected on 16 November 2026. All examples are fictional; they illustrate the workflow and are not business records. Amounts are EGP unless units are shown. The dashboard reads/writes the Drive workbook directly and keeps no workbook copy on the server.

## The basic flow

Set the period and opening balances in Setup. Record earned sales in Sales and actual customer cash movements in Receipts. Record incurred supplier bills in Costs & Bills and actual settlements in Supplier Payments. Track filament purchases and consumption in Filament Inventory. Register durable equipment in Fixed Assets. Use Capital & Loans for funding and debt movements. Use Accruals only for supported period-end items missing from the normal ledgers. Review the calculated statements and aging reports.

AR (accounts receivable) is what customers owe the business; AP (accounts payable) is what the business owes suppliers. Aging groups unpaid amounts by overdue days. An earned unpaid invoice increases revenue and AR, but not cash. A quote is not a sale; a promise to pay is not a receipt.

## Input ledgers

### Sales — earned customer sales

One row per earned invoice/sale. Do not make extra sales rows for split payments.

| Column | Purpose |
|---|---|
| Invoice ID | Unique invoice key; link receipts and job costing with this exact value. |
| Earned date | Date the work was earned; determines the income period. |
| Due date | Payment deadline; used in AR aging. |
| Customer | Customer name. |
| Job ID | Related job key, when available. |
| Description / print | Product or service sold. |
| Net sales (EGP) | Price before VAT. |
| VAT rate | Applicable rate; default comes from Setup. Confirm tax treatment. |
| VAT amount | Calculated tax. |
| Invoice total | Net sales plus VAT. |
| Receipts applied | Calculated from linked receipts/advance applications. |
| Open receivable | Calculated unpaid amount. |
| Status | Calculated Open, Overdue or Paid status. |
| Notes | Additional context. |

Example: create one sale for an illustrative EGP 1,000 custom print when earned. If EGP 400 arrives later, enter it in Receipts against the same invoice ID; the rest stays in AR.

### Receipts — customer cash and advances

One row per cash receipt, advance, advance application or refund event. Select the appropriate workbook dropdown value.

| Column | Purpose |
|---|---|
| Receipt date | Actual receipt/application date. |
| Receipt reference | Bank, wallet, receipt or other reference. |
| Invoice ID | Exact related Sales invoice ID when applicable. |
| Receipt type | Cash receipt, Customer advance, Advance applied or Refund, as offered by the workbook. |
| Amount (EGP) | Amount of this event. |
| Method | Payment method dropdown. |
| Cash account | Account receiving the cash. |
| Customer | Customer name. |
| Order / notes | Order reference or explanation. |

Example: record EGP 400 actually received against INV-EXAMPLE-001 as Cash receipt. When an earlier advance is applied to an earned invoice, record Advance applied; this reduces the receivable but is not new cash.

### Costs & Bills — incurred supplier obligations

One row per supplier bill. Choose treatment carefully: the treatment prevents double-counting inventory, prepayments and equipment.

| Column | Purpose |
|---|---|
| Bill ID | Unique bill key; link payment rows with this exact value. |
| Incurred date | When the cost/obligation arose. |
| Due date | Supplier deadline; used in AP aging. |
| Supplier | Supplier name. |
| Expense category | Workbook category dropdown. |
| Treatment | Operating expense, Prepaid expense, Inventory purchase, Fixed asset, Tax or other available choice. |
| Description | Goods or service received. |
| Service start / Service end | Coverage dates for prepaid services. |
| Net amount | Amount before VAT. |
| VAT rate / Input VAT | Entered rate and tax amount. Confirm local treatment. |
| Invoice total | Calculated net amount plus VAT. |
| Paid to date | Calculated from Supplier Payments. |
| Open payable | Calculated unpaid bill balance. |
| Expense this period | Calculated amount recognized in the selected period. |
| Prepaid asset at end | Calculated unexpired portion. |
| Notes | Context and support reference. |

Example: a monthly internet bill is an Operating expense incurred on its real date. Pay it with a separate Supplier Payments row. An annual service is a Prepaid expense with coverage dates. Filament is Inventory purchase; a printer is Fixed asset. Do not expense the purchase and later expense the same amount a second time.

### Supplier Payments — actual supplier settlements

One row per cash payment; instalments are separate rows linked to the same bill.

| Column | Purpose |
|---|---|
| Payment date | Date cash left the business. |
| Payment reference | Transfer or bank reference. |
| Bill ID | Exact Costs & Bills key. |
| Supplier | Supplier name. |
| Amount (EGP) | Amount paid. |
| Payment type | Operating bill, Inventory purchase, Prepaid expense, Fixed asset, Tax or available choice. |
| Method | Payment-method dropdown. |
| Cash account | Account paid from. |
| Notes | Payment details. |

Example: settle an illustrative EGP 1,000 bill with two payments of EGP 600 and EGP 400. Create two rows with the same bill ID; the bill's paid and open amounts are calculated.

### Filament Inventory — stock movement ledger

One row per movement. Enter positive grams; movement type determines direction. The dashboard's Add new filament form registers a new SKU with its first Opening or Purchase movement.

| Column | Purpose |
|---|---|
| Date | Movement date. |
| SKU / color | Exact registered filament name. |
| Movement | Opening, Purchase, Used, Adjustment In or Adjustment Out. |
| Quantity (g) | Positive grams moved. |
| Unit cost (EGP/g) | Unit cost when relevant. |
| Movement value | Calculated quantity × cost. |
| Job ID | Related job, especially for usage. |
| Source ref / receipt | Purchase bill, receipt or support reference. |
| Notes | Explain adjustments/use; include purge, supports, tests and failed prints. |

Example: enter a Purchase of 1,000 g for an existing PLA SKU, then a separate Used movement of 120 g against a job. Filament purchases remain inventory; cost of goods sold follows actual use. The SKU summary above the rows calculates opening, purchased, used, adjusted and closing grams, average cost and stock value.

### Fixed Assets — durable equipment

One row per asset placed in service, not one per payment instalment. Depreciation and book-value columns are formulas.

| Column | Purpose |
|---|---|
| Asset ID | Unique asset key. |
| Asset description | Printer or other durable item. |
| Asset class | Asset classification. |
| Bill ID | Related bill key, where available. |
| Purchase date | Acquisition date. |
| In-service date | Date ready for use; starts depreciation. |
| Cost (EGP) | Asset cost. |
| Residual value | Expected value at end of useful life. |
| Useful life (months) | Estimated service life. |
| Accum. dep. at start | Calculated opening depreciation. |
| Depreciation this period | Calculated straight-line expense. |
| Accum. dep. at end | Calculated cumulative depreciation. |
| Book value at end | Calculated net value. |
| Notes | Serial number or support details. |

Example: register one printer with cost, dates, useful life and bill link. Record its bill and payment separately; do not treat the whole purchase as a routine operating expense. Use accountant-approved asset assumptions.

### Capital & Loans — owner and borrowing movements

One row per Owner contribution, Owner draw, Loan received or Loan repaid. These are not sales or supplier expenses.

| Column | Purpose |
|---|---|
| Date | Actual movement date. |
| Reference | Bank/transaction reference. |
| Movement type | Workbook dropdown for contribution, draw or loan movement. |
| Description | Who or what it relates to. |
| Amount (EGP) | Positive amount; movement type determines report direction. |
| Cash / bank account | Account involved. |
| Notes | Additional context. |

Example: money added by an owner is Owner contribution; loan principal repaid is Loan repaid. Loan principal is not an operating expense.

### Accruals — supported period-end adjustments

One row per earned-but-uninvoiced revenue or incurred-but-unbilled expense not already recorded in Sales or Costs & Bills.

| Column | Purpose |
|---|---|
| Adjustment date | Recognition date. |
| Type | Accrued revenue or Accrued expense. |
| Category | Expense category when relevant. |
| Customer / supplier / details | Counterparty and description. |
| Amount recognized (EGP) | Amount for the adjustment. |
| Open balance at end (EGP) | Closing unpaid/unbilled balance. |
| Reviewed? | Owner review status. |
| Support / notes | Evidence and reversal/follow-up details. |

Example: work earned before period end but not invoiced may need an Accrued revenue row, supported by the work record. Coordinate its reversal when invoiced later so revenue is not duplicated. Ask an accountant about material or uncertain adjustments.

### Failure Log — print failure and rework analysis

One row per failure/rework event. This log does not replace the Used inventory movement for the same wasted material.

| Column | Purpose |
|---|---|
| Failure ID | Unique event key. |
| Date | Failure date. |
| Job ID | Related job key. |
| Cause / stage | Failure reason or process stage. |
| SKU | Filament used. |
| Wasted filament (g) | Actual waste grams. |
| Unit cost (EGP/g) | Cost per gram. |
| Material loss | Calculated material cost. |
| Print hours | Failed print time. |
| Electricity estimate | Calculated using Setup assumptions. |
| Other direct cost | Additional direct cost. |
| Recovered value | Any value recovered. |
| Net failure cost | Calculated loss after recovery. |
| Notes | Cause and corrective action. |

Example: log a failed print using 35 g of PLA and separately record 35 g Used in Filament Inventory with the same job reference. This keeps both stock and failure cost visible.

### Job Costing — per-job estimate and contribution

One row per job estimate/summary. This is analysis, not a second Sales entry. Quotes are not earned sales.

| Column | Purpose |
|---|---|
| Job ID | Unique job key. |
| Invoice ID | Exact related Sales key, if issued. |
| Customer | Formula linked from sale. |
| Job / model | Print description. |
| Print date | Production date. |
| Slicer grams | Planned filament estimate. |
| Purge allowance | Calculated estimate from Setup. |
| Planned grams | Calculated slicer plus purge. |
| Actual filament cost | Calculated from inventory usage. |
| Print hours | Actual/estimated hours. |
| Energy estimate | Formula using Setup assumptions. |
| Maintenance estimate | Formula using reserve assumption. |
| Failure allowance | Formula using failure assumption. |
| Estimated direct cost | Calculated job cost. |
| Net invoice revenue | Formula linked to sale. |
| Contribution | Revenue less estimated direct cost. |
| Margin | Calculated contribution margin. |
| Status | Dropdown, e.g. Quoted, Completed, Failed or Rework. |
| Notes | Quote or production context. |

Example: create a Quoted job with planned grams and hours. When work is completed, enter the earned sale separately in Sales and link its invoice ID. Do not book quoted value as revenue.

## Calculated reports — read and review

These are formula/report sheets. Do not type over their formulas. The dashboard may hide explanatory columns for a cleaner view; the source workbook retains them.

### Dashboard

Headline revenue, gross/net profit, closing cash, customer receivables, supplier payables, filament inventory and balance check; monthly revenue/net profit; operating costs by category. Start here, then inspect the underlying ledger/report.

### Income Statement

Rows: invoiced revenue; accrued revenue; total revenue; material cost/COGS; gross profit; operating expenses by category; depreciation; total operating expenses; net profit/loss; and monthly trend. Columns are line item, current-period EGP and Basis/Recognition explanation. Basis is explanatory text, not a transaction value. The dashboard hides Basis in its table view only.

### Balance Sheet

Snapshot at report end: cash, receivables, filament stock, prepayments, VAT recoverable, equipment, payables, accrued expenses, customer advances, VAT payable, loans and owners' equity. The final balance check should be zero. Review source entries and assumptions if it is not.

### Cash Flow

Opening cash; invoice receipts; advances received; supplier/operating payments; equipment purchases; owner/loan proceeds; owner draws/repayments; net change and closing cash. It tracks cash timing, so it differs from profit.

### Equity Statement

Opening equity + owner contributions − owner draws + net profit = closing equity. Closing equity should agree with the Balance Sheet.

### AR Aging

Formula rows derived from Sales less linked Receipts: invoice ID, customer, document date, due date, open balance and not-due/0–30, 31–60 and over-60-day buckets. Use it to prioritize customer follow-up; inspect the linked source entries first.

### AP Aging

Formula rows derived from Costs & Bills less linked Supplier Payments: bill ID, supplier, incurred date, due date, open balance and the same aging buckets. Use it to plan supplier settlements.

### Tax Summary

Output VAT on sales, input VAT on bills, net payable/(potentially recoverable), and period VAT. This is a tracker, not tax advice. VAT defaults to zero; confirm registration and treatment with an Egyptian accountant.

### Key Ratios

Gross margin, net margin, current ratio, liabilities/equity, material cost/closing stock, and approximate receivable days. These are management indicators, not tax, audit or lending measures; they are only as good as the source data.

### Lists

Source choices for expense categories, bill treatment, inventory movements, receipt types, payment methods, payment types, capital movements, accrual types, registered filament SKUs and job statuses. Use exact offered values. Change controlled lists deliberately in the workbook owner flow; do not invent a dropdown choice.

## Worked event sequences

### Sale, then payment

1. Enter one Sales row when work is earned, including invoice ID and due date.
2. On the date money actually arrives, enter a Receipts row linked to that invoice.
3. The unpaid part remains in AR Aging. Cash Flow changes only on receipt.

### Supplier bill, then instalments

1. Enter one Costs & Bills row on its incurred date.
2. Enter each actual settlement as a Supplier Payments row with the exact bill ID.
3. The remaining unpaid balance appears in AP Aging.

### Filament purchase, then usage

1. Record the supplier obligation as Inventory purchase, if a bill exists.
2. Record the Purchase stock movement with quantity, unit cost and bill/receipt reference.
3. Record Used movements when material is consumed, including purge and failures.
4. Do not expense the purchase as operating cost as well as charging material use to COGS.

### Equipment purchase on credit

1. Enter the supplier bill with Fixed asset treatment.
2. Register one asset with bill ID and in-service details.
3. Record settlements in Supplier Payments using Fixed asset payment type.
4. Review formula depreciation and book value with an accountant.

## Safe entry checklist

- Use unique IDs and exact links. Ask the owner when an invoice, bill or job match is unclear.
- Use earned dates for sales, incurred dates for bills, and actual dates for cash movements.
- Enter one real event per row, positive amounts, and exact dropdown choices.
- Keep a quote separate from a sale and a payment separate from a bill.
- Do not edit the workbook in Excel while the dashboard is saving; refresh and reconcile if another edit is detected.
- Review each AI draft before approving its save.
- Keep source invoices and receipts in appropriate document storage.
- This management workbook does not replace professional accounting, payroll or Egyptian tax advice.

## Items to verify in the source workbook

In the current source workbook, the Cash Flow equipment-purchases formula text appears malformed. Also the Balance Sheet VAT recoverable/payable links appear inconsistent with the Tax Summary convention (positive net VAT means payable; negative means potentially recoverable). Verify these report outputs with an accountant before relying on them. No accounting values were changed to prepare this guide.
