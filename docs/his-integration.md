# HIS integration

How CaseFlow could get its data into the hospital information system (HIS, German *KIS*), and the terms you need to follow the discussion. This is a summary to decide from, not a decision: nothing here is scheduled yet. The README's roadmap lists the ISiK interface as an outlook.

For the FHIR data model itself, see the [FHIR & IPS guide](fhir-ips-guide.md).

> **Verify before relying on it:** points marked *(to verify)* are from general knowledge, not checked against the current specifications (gematik, HL7). ISiK in particular changes from level to level.

## Contents

1. [Terms](#1-terms)
2. [What CaseFlow is, in FHIR terms](#2-what-caseflow-is-in-fhir-terms)
3. [How data gets into a HIS](#3-how-data-gets-into-a-his)
4. [Integration options](#4-integration-options)
5. [Recommended path](#5-recommended-path)
6. [Open questions](#6-open-questions)

---

## 1. Terms

| Term | Meaning |
|---|---|
| **EHR** | *Electronic health record.* Both the patient record and the software that holds it. In a hospital, that software is the HIS. |
| **HIS / KIS** | Hospital information system (*Krankenhausinformationssystem*), e.g. ORBIS, Nexus, M-KIS, iMedOne. It is the hospital's patient record and has its own database. |
| **Communication server** | The hospital's integration engine (e.g. Orchestra, Cloverleaf, Mirth). It routes and translates messages between the HIS and the departmental systems (lab, radiology, ECG, …). Almost every hospital has one. |
| **HL7 v2** | The message format hospitals have used for decades, e.g. ADT (patient movements), ORU (results) and MDM (documents). Still the most common way into a HIS. |
| **ADT** | *Admission, Discharge, Transfer.* The HL7 v2 messages in which the HIS announces patient movements, e.g. A01 admission, A04 registration (often used for ED and outpatient visits), A02 transfer, A03 discharge, A08 changed patient data. The communication server passes them to every departmental system, so each one knows which patients are in the house, with patient ID and case number. Which events a hospital uses for ED patients differs from site to site. |
| **ISiK** | *Informationstechnische Systeme im Krankenhaus.* A German standard, specified by gematik on a legal basis (§373 SGB V). It requires HIS vendors to offer standardized FHIR R4 interfaces, in modules (Basis, Vital Signs, Medication, Document Exchange, Appointment Scheduling, Security) and in levels (*Stufen*) with deadlines. Vendors have their systems confirmed as compliant. |
| **SMART** | *Substitutable Medical Applications, Reusable Technologies*, an HL7 standard. OAuth 2.0 and OpenID Connect profiled for healthcare, so one app can run with any EHR. With an *EHR launch*, the HIS opens the app with the current patient and encounter and a login token. |
| **FHIR server** | Two meanings, see below. |

**"FHIR server" means two different things:**

1. **A role:** any system that answers the FHIR REST API (`[base]/Patient/123`, search parameters, `[base]/metadata` with a `CapabilityStatement`). What sits behind it does not matter. A HIS with an ISiK interface plays this role as a **facade**: its data stays in its own database.
2. **A product:** software whose job is storing FHIR resources, e.g. HAPI FHIR, Blaze or the cloud services from Azure, Google and AWS. It is a database that speaks FHIR.

A FHIR server never stands alone: it is either an interface on an existing system or a database another application uses. In hospitals the role is common, mostly as the ISiK interface of the HIS. The product is used where a FHIR database is needed: research data centres of the Medizininformatik-Initiative (Blaze, HAPI), health apps and analytics. It does not replace the HIS as the patient record.

---

## 2. What CaseFlow is, in FHIR terms

- **Not a FHIR server.** The backend stores JSON files itself, and its API is its own (`/api/cases/{id}` instead of `/QuestionnaireResponse/{id}`, no `/metadata`, no standard search parameters). A generic FHIR client cannot talk to it.
- **An application that uses FHIR as its data format.** Forms are `Questionnaire`s, cases are `QuestionnaireResponse`s, errors are `OperationOutcome`s, lists are `searchset` Bundles, and versions use `meta.versionId` and `ETag`. That is enough, since only CaseFlow's own web app calls this API.
- **A temporary store.** CaseFlow holds a case only until it is in the HIS. Every option below hands the data over and keeps nothing long-term.
- **A FHIR client toward the hospital.** When CaseFlow talks to the HIS through ISiK, the HIS is the server and CaseFlow the client. This is the role that matters for integration.

---

## 3. How data gets into a HIS

Most HIS are not required to accept structured data written by outside apps. As far as we know, ISiK so far mainly requires **reading and searching** (Patient, Encounter, Condition, …). The part where the HIS is expected to accept writes is **documents**, in the Document Exchange module *(to verify: which level requires it)*.

From most to least realistic:

| Route | How | Works where | CaseFlow needs |
|---|---|---|---|
| **1. Free text, pasted in** | The physician copies the generated report into the HIS. | Everywhere, from day one | Free-text report (planned) |
| **2. Document, filed in the HIS** | A PDF or text report, as an HL7 v2 message (MDM or ORU) through the communication server, or as an ISiK `DocumentReference`. This is how ECG, ultrasound and anaesthesia systems deliver results today. | Most hospitals, after a small integration project | Report as a document (PDF) plus patient and case number |
| **3. Structured data** | The FHIR bundle; the communication server translates it into what the HIS accepts, or a vendor-specific FHIR write API. | Hospital by hospital, a mapping project at each site | FHIR bundle (planned) |

**Why the FHIR bundle is still worth building without write access:**

- **One source for every output.** If the free text and the PDF are generated from the extracted resources, not straight from the form answers, text and structured data cannot contradict each other.
- **Ready for when receivers exist.** Hospitals that can take structured data use the same bundle. Only the delivery route changes.
- **IPS for further treatment:** transfer to another hospital, discharge.
- **Research and quality:** the Medizininformatik-Initiative's core data set is FHIR, so coded ED cases could be passed on to a data integration centre without conversion. CaseFlow would hand them over at transfer time and keep nothing; any longer-term store belongs to the receiving side.
- **Pull instead of push:** the HIS or the communication server can fetch `GET /api/cases/{id}/export` itself (already planned as "direct access" in the README).

---

## 4. Integration options

The three options below are not exclusive. A real deployment usually combines them, see [section 5](#5-recommended-path).

### A. Standalone, beside the HIS (today)

CaseFlow runs on its own; the physician is the integration.

```mermaid
flowchart LR
    P[Phone<br/>case form] --> B[CaseFlow backend]
    D[Desktop<br/>dashboard] <--> B
    D -- "copy free text" --> H[HIS]
    B -. "ISiK read: patient, encounter (optional)" .-> H
```

- **Data in:** the free text, pasted by hand (route 1).
- **Patient identification:** typed in by hand, unless CaseFlow reads it from the HIS through ISiK (`Patient`, `Encounter` search). ISiK read access is the part most widely required, so this is the easiest technical step toward the HIS.
- **Effort for the hospital:** none without the ISiK read; with it, a client registration and network access.
- **Limits:** no structured data in the HIS; typing errors in patient data are possible; the physician has to remember to transfer.

### B. Through the hospital's communication server

CaseFlow becomes one more departmental system, connected the way the lab or the ECG system is.

```mermaid
flowchart LR
    B[CaseFlow backend] -- "report as document<br/>(HL7 v2 MDM/ORU or FHIR)" --> K[Communication server]
    K -- "ADT: admitted ED patients" --> B
    K <--> H[HIS]
    K -. "FHIR bundle, mapped (later)" .-> H
```

- **Data in:** a document (route 2), later structured data mapped by the communication server (route 3). CaseFlow only needs to know the communication server's interface, not the HIS's. The communication server handles the HIS-specific parts.
- **Patient identification:** the communication server can send CaseFlow an **ADT feed** (see [Terms](#1-terms)). CaseFlow then shows the physician a list of patients currently registered in the ED to pick from, with patient ID and case number already filled in. No typing, no wrong assignment. This fits CaseFlow's temporary storage: it keeps only the patients currently in the ED and drops each one on discharge or transfer (A03, A02) or after a fixed time.
- **What CaseFlow needs:** an outgoing interface (HL7 v2 MDM/ORU with a PDF, or FHIR, depending on what the communication server takes), and optionally an incoming ADT interface. Both are standard work for hospital integration teams.
- **Effort for the hospital:** an interface project with the integration team: set up the channel and the mapping, plus a test phase. This is the route hospital IT knows best.
- **Limits:** set up per hospital; every communication server is configured differently. HL7 v2 is a new skill for the team.

### C. As part of the HIS

The physician opens CaseFlow from inside the HIS, with the patient already selected.

```mermaid
flowchart LR
    H[HIS<br/>patient open] -- "SMART EHR launch<br/>(patient, encounter, token)" --> D[CaseFlow web app]
    D <--> B[CaseFlow backend]
    B -- "ISiK: read patient,<br/>write document" --> H
```

- **Launch:** with **SMART EHR launch**, the HIS opens CaseFlow with a launch code. CaseFlow gets a token plus the current `patient` and `encounter`, and the physician is already logged in. Many HIS can also open an external URL with parameters such as the case number; that is simpler but carries no secure login or authorization *(to verify per vendor)*.
- **Data in:** through ISiK, the report as a `DocumentReference` (route 2), structured data only where the vendor supports it.
- **Patient identification:** solved by the launch context.
- **Limits:**
  - It needs a HIS with SMART and ISiK support, configured for CaseFlow, so it depends on the vendor and the ISiK level.
  - It fits the desktop dashboard, not the phone at the bedside. On the phone the HIS is usually not running, so it would be a *standalone launch*: CaseFlow starts on its own and the physician logs in and picks the patient.

### Comparison

| | A. Standalone | B. Communication server | C. Part of the HIS |
|---|---|---|---|
| Data in the HIS | Free text (by hand) | Document, later structured | Document, structured where supported |
| Patient identification | By hand, or ISiK read | ADT feed | Launch context |
| Login | CaseFlow's own (later hospital accounts) | CaseFlow's own (later hospital accounts) | Single sign-on through the HIS |
| Depends on | Nothing | Hospital integration team | HIS vendor, ISiK level, SMART support |
| Works on the phone | Yes | Yes | Desktop only (phone: standalone launch) |
| Effort per hospital | None to small | Medium | Medium to large |

---

## 5. Recommended path

1. **Now (prototype):** option A. The free-text report is the product. Build the FHIR extraction as the layer the free text is generated from.
2. **First pilot:** option A plus patient lookup, either an ISiK read (`Patient`, `Encounter`) or an ADT feed from the communication server. This answers the open question on patient identification.
3. **First real integration:** option B, the report as a document into the HIS through the communication server (or ISiK Document Exchange where the HIS supports it). This is the route hospital IT knows.
4. **Later, where a hospital wants it:**
   - structured data through the communication server;
   - SMART launch from the HIS for the desktop dashboard (option C);
   - the IPS for transfers.

---

## 6. Open questions

- **Wording in the README:** it says cases are transferred "either as HL7 FHIR R4 resources … or as a free-text report". This suggests both are equally realistic today. They are not (see [section 3](#3-how-data-gets-into-a-his)), so the README could say so.
- **Patient identification:** ISiK read, ADT feed, or both?
- **Delivery format for documents:** PDF, plain text, or FHIR `DocumentReference`? It depends on what the pilot hospital's communication server or HIS accepts.
- **Pilot hospital:**
  - which HIS and which ISiK level;
  - which communication server;
  - whether SMART is supported.
