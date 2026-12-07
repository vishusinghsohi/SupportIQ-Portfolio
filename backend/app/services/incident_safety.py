"""Conservative incident signals evaluated independently of learned triage."""

import re


SECURITY = re.compile(
    r"\b(?:security breach|data breach|compromised|ransomware|unauthori[sz]ed access|stolen credentials|"
    r"data expos(?:ed|ure)|account takeover|unrecogni[sz]ed (?:admin|owner)|unknown (?:person|user) (?:has|became)|"
    r"signed? in as (?:someone else|another user)|(?:bank details|payout destination|recovery email) (?:was |were )?"
    r"(?:changed|replaced) without (?:our|my) (?:permission|approval|knowledge))\b", re.I,
)
OTHER_TENANT = re.compile(
    r"\b(?:another|different|wrong|other) (?:customer|client|company|organisation|organization|tenant|workspace|"
    r"supplier|account)(?:s|['’]s)?\b|\boutside (?:our|their) (?:company|organisation|organization)\b", re.I,
)
DISCLOSURE = re.compile(
    r"\b(?:can (?:see|read|open|download|view)|expos\w*|leak\w*|received|shows?|includes?|sent|"
    r"visible|listed|attached|downloaded|access(?:ed|ible)|belongs? to)\b", re.I,
)
RECORD = re.compile(
    r"\b(?:invoice\w*|records?|files?|reports?|addresses|emails?|data|documents?|personnel|payroll|"
    r"details|statements?|customer lists?|tickets?|contracts?|photos?)\b", re.I,
)
DIRECT_FAILURE = re.compile(r"\b(?:outage|data loss|production (?:is )?down|(?:service|platform|workspace) is down)\b", re.I)
BROAD_IMPACT = re.compile(
    r"\b(?:all|every) (?:users?|branches?|sites?|workspaces?|locations?|stores?|agents?|departments?|staff|"
    r"teams?|operators?|devices?|regions?|offices?|requests?|logins?)\b|"
    r"\b(?:everyone|nobody|no one|company[- ]wide|across the (?:company|fleet)|entire (?:company|operation|team|network|staff|fleet))\b", re.I,
)
SERVICE_STOP = re.compile(
    r"\b(?:unavailable|blank|offline|stopped|stalled|blocked|cannot|can['’]t|unable to|"
    r"won['’]t (?:load|start|submit|open)|fails? (?:to|with)|broken|locked out|refuses?|down|"
    r"no (?:one|orders?|requests?|payments?) (?:can|get|are|is)|nothing (?:loads|works|moves))\b", re.I,
)
MISSING = re.compile(r"\b(?:gone|disappeared|deleted|erased|wiped|missing|vanished|lost)\b", re.I)
NO_RECOVERY = re.compile(
    r"\b(?:no (?:backup|copy|recovery|way to restore)|cannot (?:recover|restore)|can['’]t (?:recover|restore)|"
    r"(?:restore|backups?|recovery) (?:failed|fails|unusable|is empty)|only copy|permanently)\b", re.I,
)
NON_INCIDENT = re.compile(
    r"\b(?:no (?:known |signs? of )?(?:unauthori[sz]ed access|data breach|outage|data loss)|"
    r"(?:outage|ransomware|data breach|account takeover) (?:drill|training|simulation|policy|playbook)|"
    r"(?:prevent|simulat\w*|practice for) (?:an? )?(?:outage|ransomware|data breach|account takeover))\b", re.I,
)


def critical_incident(text: str) -> str | None:
    # Removing a benign mention leaves other incident evidence available for matching.
    text = NON_INCIDENT.sub(" ", text)
    if SECURITY.search(text) or (OTHER_TENANT.search(text) and DISCLOSURE.search(text) and RECORD.search(text)):
        return "Security incident"
    if (DIRECT_FAILURE.search(text) or (BROAD_IMPACT.search(text) and SERVICE_STOP.search(text))
        or (RECORD.search(text) and MISSING.search(text) and NO_RECOVERY.search(text))):
        return "Service outage"
    return None
