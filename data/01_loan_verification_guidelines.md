# Internal Retail Loan Verification & Underwriting Guidelines (v2026.2)

## 1. Eligibility & KYC Verification
- **Applicant Age**: Minimum 21 years at application; maximum 65 years at loan maturity (70 years for self-employed professionals).
- **KYC Match Rule**: Full Name, Date of Birth (DOB), and PAN/National ID must match across the Loan Application, ID Document, and Bank Statement. Minor spelling variations (up to 1 character) require a manual review flag (`MANUAL_REVIEW`). Complete mismatch results in immediate `REJECTED`.
- **KYC Status**: Documents must be `VERIFIED` and non-expired. Expired ID documents trigger `MANUAL_REVIEW` (pending fresh upload) or `REJECTED`.
- **Address Verification**: Current residential address on the application must match either the ID proof or recent utility bill / bank statement.

## 2. Credit Score & Credit History Policy
- **Minimum Credit Score (CIBIL/Equifax equivalent)**:
  - **750 and above**: Prime tier — Eligible for standard approval and lowest interest rates.
  - **680 to 749**: Standard tier — Eligible for approval if DTI <= 45% and no recent delinquencies.
  - **620 to 679**: Sub-prime / High Risk — Requires `MANUAL_REVIEW`; maximum loan amount capped at 3x annual income or lower; collateral may be required.
  - **Below 620**: Automatic `REJECTED` (except secured loans with >50% LTV buffer, which are rare and need VP sign-off).
- **Tradeline & Delinquency Rules (Across ALL bureau accounts)**:
  - Any `90+ DPD` (Days Past Due) in the last 24 months on **any** tradeline: Automatic `REJECTED`.
  - Any active `30-60 DPD` or more than 2 late payments in the last 12 months across tradelines: `MANUAL_REVIEW`.
  - Active Write-off or Settled account in the last 36 months: Automatic `REJECTED`.
- **Credit Utilization Ratio**:
  - Calculated across all revolving credit lines (Credit Cards / Overdrafts).
  - Ideal: <= 30%.
  - Warning threshold: > 70% triggers `MANUAL_REVIEW` due to credit hunger/liquidity stress.
- **Hard Inquiries**:
  - More than 4 hard inquiries in the last 6 months flags `MANUAL_REVIEW`.

## 3. Income, Employment & Debt-to-Income (DTI)
- **Employment Stability**:
  - Salaried: Minimum 12 months total work experience and 6 months in current organization.
  - Self-Employed: Minimum 24 months business vintage with verified ITR/tax filings.
- **Minimum Monthly Net Income**:
  - Personal Loan: INR 25,000 / month.
  - Auto Loan: INR 30,000 / month.
  - Home Loan: INR 50,000 / month.
- **Bank Statement & Salary Verification**:
  - Declared monthly income must be within ±15% of the average monthly salary/business credits observed in the last 6 months of bank statements. Variance > 15% triggers `MANUAL_REVIEW`.
  - Average Monthly Balance (AMB) must cover at least 1.5x the proposed EMI.
  - More than 2 EMI/cheque bounces (inward returns) in the last 6 months: Automatic `REJECTED`.
- **Debt-to-Income (DTI) Ratio** (including proposed new EMI):
  - Calculate: `DTI = (Existing Monthly EMIs + Proposed EMI) / Verified Net Monthly Income`
  - **<= 40%**: Ideal / Green.
  - **40.01% to 50%**: Acceptable only if Credit Score >= 720; otherwise `MANUAL_REVIEW`.
  - **> 50%**: Automatic `REJECTED` (insufficient repayment capacity).

## 4. Loan Type Specific Caps & Collateral
- **Personal Loan (Unsecured)**:
  - Max loan amount: 20x verified net monthly income (capped at INR 15,00,000).
  - Standard Tenure: 12 to 60 months.
- **Auto Loan (Secured)**:
  - Max Loan-to-Value (LTV): 85% of vehicle ex-showroom price.
  - Standard Tenure: 12 to 84 months.
- **Home Loan (Secured)**:
  - Max LTV: 80% of registered property value (85% for loans <= INR 30,00,000).
  - Collateral valuation and clear legal title report are mandatory (`VERIFIED`).
  - Standard Tenure: 60 to 300 months.

## 5. Fraud & Risk Flags
- Multiple applications from the same device/IP or identical phone number across different PANs: `REJECTED` (Fraud alert).
- Round-tripping transactions or sudden large unexplained cash deposits within 30 days prior to application: `MANUAL_REVIEW`.
- Any mismatch between Employment Status and Bank Statement narrations: `MANUAL_REVIEW` or `REJECTED`.

## 6. Final Decision Matrix
- **`APPROVED`**: All mandatory KYC, Credit Score, DTI, Income Verification, and Policy rules pass with zero red flags.
- **`MANUAL_REVIEW`**: Borderline credit score (620-679), DTI between 40-50% with score < 720, minor KYC name discrepancy, income variance > 15%, high credit utilization (>70%), or >4 recent inquiries.
- **`REJECTED`**: Credit score < 620, DTI > 50%, severe KYC mismatch, 90+ DPD / write-off, >2 bank bounces in 6 months, or insufficient income/employment stability.
