# DeepVault Witness for Odoo

Zero-content SHA-256 cryptographic sealing, live drift detection, and tamper-evident verification dossiers for Odoo (Community & Enterprise).

## Features
- **Zero-Content Out-of-Band Witnessing:** Computes `SHA-256` hashes locally inside Odoo and anchors fingerprints, actor attestations, and UTC timestamps into an external forward-linked cryptographic ledger ([DeepVault](https://getdeepvault.com))—no document bytes leave your Odoo server.
- **Universal Business Record & Attachment Sealing:** Seal any `ir.attachment` or trigger **Action → Seal Attachments with DeepVault** directly from Purchase Orders, Invoices, Sales Orders, Inventory Pickings, Products, Partners, or any chatter-enabled Odoo record (automatically rendering its QWeb PDF if none is attached yet).
- **Automatic PDF Sealing:** Configurable server-wide auto-sealing for generated PDFs across selected models (`account.move`, `sale.order`, `purchase.order`, or `*`).
- **Live Drift Detection & Chatter Proof:** Attachments display live **Sealed (Clean)** / **Drifted (Tamper Alert)** badges and post verifiable SHA-256 + Dossier links straight into the record Chatter.
- **Audit Exports & Dossiers:** Printable HTML/PDF Verification Dossiers plus Asset Manifest and Cryptographic Audit Ledger CSV exports.
- **MSP & Reseller Partner Attribution:** Built-in `MSP / Reseller Partner Code` field in Settings to track client deployments from 14-day Free Trial through Pro upgrade.

## Compliance Alignment
Technical controls supporting **FDA 21 CFR Part 11**, **GxP**, **ISO 9001**, **AS9100**, **CMMC / NIST SP 800-171**, **FINRA**, **SOX**, and **Proof of Delivery** workflows using FIPS 180-4 SHA-256 hashing.

## Plans & Support
- 1-click **14-Day Free Trial** (up to 500 seals) in *Settings → DeepVault Witness*
- Self-serve Pro ($99/mo) & Enterprise/BYOS plans at [https://getdeepvault.com](https://getdeepvault.com)
- Support & MSP Partner Program: `support@getdeepvault.com`
