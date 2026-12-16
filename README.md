\# Clipboard Health — CRM Reconciliation Assessment



\## Project Overview



This project reconciles Bellhaven facility information published on its website against records in the CRM system.



The solution combines automated data collection, reconciliation analysis, a Streamlit-based review interface, and a GitHub Actions workflow designed to support recurring checks.



The objective is to improve data accuracy while maintaining human oversight of potentially sensitive CRM changes.



\## Solution Components



| File | Purpose |

|---|---|

| `scrape\_bellhaven.py` | Collects facility information from the Bellhaven website. |

| `fetch\_crm\_accounts.py` | Retrieves CRM account information for comparison. |

| `analyze\_reconciliation.py` | Analyzes discrepancies and potential matches. |

| `reviewer\_app\_v4.py` | Provides an interactive Streamlit interface for reviewing reconciliation findings. |

| `.github/workflows/daily-reconciliation.yml` | Defines a scheduled reconciliation workflow. |



\## Reconciliation Approach



The reconciliation process uses identifying information, including facility names and geographic details, to evaluate possible matches between website facilities and CRM records.



The workflow is designed to distinguish between findings that have sufficient supporting evidence and situations requiring additional review.



Ambiguous records are not automatically treated as confirmed matches. Human judgment remains important when reviewing duplicate candidates, conflicting information, or potentially incorrect account associations.



\## Work Completed



During the assessment:



\- Collected information for 34 Bellhaven communities.

\- Retrieved and analyzed 127 CRM accounts following reconciliation work.

\- Investigated discrepancies involving facility information, matching, and account records.

\- Implemented and verified CRM corrections through a controlled review process.

\- Developed a Streamlit interface to support reconciliation review and maintain visibility into decisions.

\- Prepared a scheduled workflow to repeat data collection and discrepancy analysis.



Not every discrepancy warrants an automatic CRM update. Uncertain findings are retained for review rather than forcing an unsupported correction.



\## Local Setup



\### Requirements



\- Python

\- Required Python packages, including Streamlit, Requests, Beautiful Soup, and python-dotenv

\- Authorized CRM API credentials



Install the main dependencies:



```bash

pip install streamlit requests beautifulsoup4 python-dotenv

```



\### Credentials



Create a local `.env` file containing the authorized CRM API token:



```text

CRM\_API\_TOKEN=YOUR\_AUTHORIZED\_TOKEN

```



Do not commit `.env`, API tokens, private CRM exports, or sensitive account information to GitHub.



\### Launch the Review Interface



From the project directory, run:



```bash

python -m streamlit run reviewer\_app\_v4.py

```



The review interface uses local reconciliation data and authorized CRM access. Supporting datasets must be generated or provided in the appropriate local configuration before the application can be used.



\### Run the Reconciliation



The core analysis sequence is:



```bash

python scrape\_bellhaven.py

python fetch\_crm\_accounts.py

python analyze\_reconciliation.py

```



These scripts perform data collection and discrepancy analysis. CRM modifications are separate from the scheduled analysis workflow.



\## Automated Reconciliation



The repository contains a GitHub Actions workflow configured to run daily at 12:00 UTC. It can also be initiated manually through GitHub Actions.



The workflow runs the website collection, CRM retrieval, and reconciliation analysis scripts.



The CRM API token must be configured as a GitHub Actions repository secret named `CRM\_API\_TOKEN`.



The automation is intended for detecting and reporting discrepancies, \*\*not automatically approving or applying potentially incorrect CRM changes\*\*.



\## Review and Data Quality Safeguards



The solution prioritizes:



\- Human review of uncertain or ambiguous matches.

\- Separation of discrepancy detection from CRM modification.

\- Traceability of reconciliation decisions.

\- Verification of changes against CRM records.

\- Protection of API credentials and private account data.

\- Avoidance of unsupported assumptions when identifying facility matches.



\## Limitations and Future Improvements



The current solution is an assessment implementation rather than a fully deployed production system.



Potential enhancements include more comprehensive automated tests, stronger exception handling, a persistent reconciliation history, enhanced matching confidence criteria, and expanded monitoring of recurring runs.



Production deployment would also require appropriate credential management, access controls, monitoring, and operational review.



\## Demonstration



A recorded walkthrough demonstrates the reconciliation review interface and selected CRM verification and review activities.



**Demo video:** [Watch the CRM Reconciliation Walkthrough](https://drive.google.com/file/d/163hUumz-NGeNRdQEcm38ESCrSUu__jlV/view?usp=drive_link)



\## Summary



This project demonstrates a practical approach to CRM data reconciliation by combining automated collection and analysis with controlled human review.



The intended outcome is improved account accuracy, more efficient discrepancy identification, and a repeatable process for ongoing data-quality monitoring.
