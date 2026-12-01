"""CA-08 skill vocabulary and career-goal reference profiles (deterministic).

Used by the proof score, skill gap, roadmap, readiness and ATS matching. Nothing
here is an institute fact or a job requirement: the goal profiles are CampusAI's
built-in, general reference profiles and are always labelled that way in the
UI ("CampusAI reference - general guidance"). Students may also enter a custom
goal with their own target skills, so these profiles are not the only options.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

REFERENCE_LABEL = "CampusAI reference profile (general guidance, not an institute or employer requirement)"

# canonical name -> (category, aliases). Aliases are matched case-insensitively
# on word boundaries; names marked in _CONTEXT_ONLY need context (see below).
_SKILLS: dict[str, tuple[str, tuple[str, ...]]] = {
    # languages
    "Python": ("language", ("python", "python3")),
    "Java": ("language", ("java", "core java")),
    "JavaScript": ("language", ("javascript", "js", "ecmascript", "es6")),
    "TypeScript": ("language", ("typescript", "ts")),
    "C": ("language", ()),
    "C++": ("language", ("c++", "cpp")),
    "C#": ("language", ("c#", "csharp")),
    "Go": ("language", ("golang",)),
    "Rust": ("language", ("rust",)),
    "Kotlin": ("language", ("kotlin",)),
    "Swift": ("language", ("swift",)),
    "PHP": ("language", ("php",)),
    "Ruby": ("language", ("ruby",)),
    "R": ("language", ()),
    "SQL": ("data", ("sql", "mysql", "postgresql", "postgres", "sqlite", "pl/sql", "t-sql")),
    "Bash": ("tools", ("bash", "shell scripting", "shell script")),
    # web
    "HTML": ("frontend", ("html", "html5")),
    "CSS": ("frontend", ("css", "css3", "sass", "scss")),
    "React": ("frontend", ("react", "react.js", "reactjs")),
    "Next.js": ("frontend", ("next.js", "nextjs")),
    "Angular": ("frontend", ("angular", "angularjs")),
    "Vue": ("frontend", ("vue", "vue.js", "vuejs")),
    "Tailwind CSS": ("frontend", ("tailwind", "tailwindcss", "tailwind css")),
    "Redux": ("frontend", ("redux",)),
    "Accessibility": ("frontend", ("accessibility", "a11y", "wcag")),
    "Responsive Design": ("frontend", ("responsive design", "responsive web design", "mobile-first")),
    "Node.js": ("backend", ("node.js", "nodejs")),
    "Express": ("backend", ("express", "express.js", "expressjs")),
    "Django": ("backend", ("django",)),
    "Flask": ("backend", ("flask",)),
    "FastAPI": ("backend", ("fastapi",)),
    "Spring Boot": ("backend", ("spring boot", "springboot", "spring framework")),
    ".NET": ("backend", (".net", "asp.net", "dotnet")),
    "REST APIs": ("backend", ("rest api", "rest apis", "restful", "restful api", "restful apis", "api design")),
    "GraphQL": ("backend", ("graphql",)),
    "Authentication": ("backend", ("authentication", "authorization", "oauth", "jwt")),
    "Microservices": ("backend", ("microservices", "microservice")),
    "System Design": ("backend", ("system design", "scalability", "distributed systems")),
    "Caching": ("backend", ("caching", "redis", "memcached")),
    "Message Queues": ("backend", ("kafka", "rabbitmq", "message queue", "message queues", "celery")),
    # data
    "MongoDB": ("data", ("mongodb", "mongo")),
    "Database Design": ("data", ("database design", "data modeling", "data modelling", "normalization", "er diagram")),
    "Excel": ("data", ("excel", "ms excel", "spreadsheets")),
    "Power BI": ("data", ("power bi", "powerbi")),
    "Tableau": ("data", ("tableau",)),
    "Data Visualization": ("data", ("data visualization", "data visualisation", "matplotlib", "seaborn", "plotly")),
    "Statistics": ("data", ("statistics", "statistical analysis", "probability", "hypothesis testing")),
    "Pandas": ("data", ("pandas",)),
    "NumPy": ("data", ("numpy",)),
    "Data Cleaning": ("data", ("data cleaning", "data wrangling", "data preprocessing")),
    "ETL": ("data", ("etl", "data pipeline", "data pipelines", "airflow")),
    "Spark": ("data", ("spark", "pyspark", "apache spark")),
    # ML / AI
    "Machine Learning": ("ml", ("machine learning", "ml")),
    "scikit-learn": ("ml", ("scikit-learn", "sklearn", "scikit learn")),
    "Deep Learning": ("ml", ("deep learning", "neural networks", "neural network")),
    "TensorFlow": ("ml", ("tensorflow", "keras")),
    "PyTorch": ("ml", ("pytorch", "torch")),
    "NLP": ("ml", ("nlp", "natural language processing")),
    "Computer Vision": ("ml", ("computer vision", "opencv", "image processing")),
    "Model Evaluation": ("ml", ("model evaluation", "cross-validation", "cross validation", "precision and recall")),
    "MLOps": ("ml", ("mlops", "mlflow", "model deployment")),
    "LLMs": ("ai", ("llm", "llms", "large language models", "large language model", "gpt", "generative ai", "genai")),
    "Prompt Engineering": ("ai", ("prompt engineering", "prompt design")),
    "RAG": ("ai", ("rag", "retrieval augmented generation", "retrieval-augmented generation")),
    "Vector Databases": ("ai", ("vector database", "vector databases", "qdrant", "pinecone", "faiss", "chroma", "embeddings")),
    "LangChain": ("ai", ("langchain", "langgraph", "llamaindex")),
    # cloud / devops
    "Git": ("tools", ("git", "github", "gitlab", "version control")),
    "Linux": ("tools", ("linux", "unix", "ubuntu")),
    "Docker": ("devops", ("docker", "containers", "containerization")),
    "Kubernetes": ("devops", ("kubernetes", "k8s")),
    "CI/CD": ("devops", ("ci/cd", "ci cd", "continuous integration", "github actions", "jenkins")),
    "AWS": ("cloud", ("aws", "amazon web services", "ec2", "aws lambda")),
    "Azure": ("cloud", ("azure", "microsoft azure")),
    "GCP": ("cloud", ("gcp", "google cloud", "google cloud platform")),
    "Terraform": ("devops", ("terraform", "infrastructure as code", "iac")),
    "Networking": ("cloud", ("networking", "tcp/ip", "dns", "computer networks", "network fundamentals")),
    "Monitoring": ("devops", ("monitoring", "prometheus", "grafana", "observability")),
    # security
    "Network Security": ("security", ("network security", "firewalls", "intrusion detection")),
    "Web Security": ("security", ("web security", "owasp", "xss", "sql injection", "csrf")),
    "Cryptography": ("security", ("cryptography", "encryption", "tls", "pki")),
    "Penetration Testing": ("security", ("penetration testing", "pentesting", "ethical hacking", "burp suite", "metasploit", "nmap")),
    "SIEM": ("security", ("siem", "splunk", "security monitoring", "incident response")),
    "Security Fundamentals": ("security", ("cybersecurity", "cyber security", "information security", "infosec")),
    # testing / fundamentals
    "Testing": ("tools", ("unit testing", "testing", "pytest", "jest", "junit", "test automation", "selenium")),
    "Data Structures & Algorithms": ("fundamentals", ("data structures", "algorithms", "dsa", "data structures and algorithms", "leetcode")),
    "OOP": ("fundamentals", ("oop", "object oriented programming", "object-oriented programming", "oops")),
    "Operating Systems": ("fundamentals", ("operating systems", "operating system")),
    "Communication": ("soft", ("communication", "presentation skills", "public speaking")),
    "Teamwork": ("soft", ("teamwork", "collaboration", "team player")),
    "Problem Solving": ("soft", ("problem solving", "problem-solving", "analytical skills")),
    "Agile": ("tools", ("agile", "scrum", "kanban", "jira")),
}

# Short, ambiguous names matched only case-sensitively in a list-like context
# ("Python, C and Go", "skills: R / SQL"), never as ordinary words.
_CONTEXT_ONLY = {"C": r"C(?![+#])", "R": r"R", "Go": r"Go"}
_CTX_BEFORE = r"(?:^|[,;/|(•·\-]|\b(?:in|and|with|using|or)\b|[Ss]kills:|[Ll]anguages:)\s*"


def _alias_pattern(alias: str) -> str:
    return r"(?<![A-Za-z0-9+#.])" + re.escape(alias) + r"(?![A-Za-z0-9+#])"


_PATTERNS: list[tuple[str, re.Pattern]] = []
for _name, (_cat, _aliases) in _SKILLS.items():
    names = {a.lower() for a in _aliases}
    if _name not in _CONTEXT_ONLY:
        names.add(_name.lower())
    if names:
        _PATTERNS.append((_name, re.compile("|".join(_alias_pattern(a) for a in sorted(names, key=len, reverse=True)), re.I)))
for _name, _core in _CONTEXT_ONLY.items():
    _PATTERNS.append((_name, re.compile(_CTX_BEFORE + _core + r"(?![A-Za-z0-9+#])", re.M)))

_CANON = {name.lower(): name for name in _SKILLS}
for _name, (_cat, _aliases) in _SKILLS.items():
    for _a in _aliases:
        _CANON.setdefault(_a.lower(), _name)


def canonical(name: str) -> str:
    """Canonical skill name for a free-text skill (unknown names are tidied, not dropped)."""
    key = " ".join((name or "").strip().split()).lower()
    if not key:
        return ""
    return _CANON.get(key) or " ".join((name or "").split())[:100]


def category(name: str) -> str:
    entry = _SKILLS.get(canonical(name))
    return entry[0] if entry else "other"


def is_known(name: str) -> bool:
    return canonical(name) in _SKILLS


def find_skills(text: str) -> list[str]:
    """Known skills mentioned in ``text`` (canonical names, in vocabulary order)."""
    if not text:
        return []
    return [name for name, pat in _PATTERNS if pat.search(text)]


def mentions(text: str, skill: str) -> bool:
    """True when ``text`` mentions ``skill`` (known skill: aliases; unknown: literal words)."""
    if not text or not skill:
        return False
    canon = canonical(skill)
    for name, pat in _PATTERNS:
        if name == canon:
            return bool(pat.search(text))
    return re.search(_alias_pattern(canon.lower()), text, re.I) is not None


# --------------------------------------------------------------------------
# Career-goal reference profiles
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class GoalProfile:
    key: str
    title: str
    summary: str
    core: tuple[str, ...]          # learn in this order
    supporting: tuple[str, ...]
    projects: tuple[tuple[str, tuple[str, ...]], ...]  # (idea, skills it exercises)
    weeks: dict[str, int] = field(default_factory=dict)  # optional per-skill estimate


GOALS: dict[str, GoalProfile] = {
    g.key: g
    for g in (
        GoalProfile(
            "full_stack", "Full-stack developer",
            "Builds both the user interface and the server/database side of web applications.",
            ("HTML", "CSS", "JavaScript", "React", "Node.js", "REST APIs", "SQL", "Git", "Authentication"),
            ("TypeScript", "Next.js", "Docker", "Testing", "Database Design", "Data Structures & Algorithms"),
            (("A task manager with login, a REST API and a SQL database, deployed online", ("React", "Node.js", "REST APIs", "SQL", "Authentication")),
             ("A responsive portfolio site with a contact form backed by your own API", ("HTML", "CSS", "JavaScript", "REST APIs"))),
        ),
        GoalProfile(
            "backend", "Backend engineer",
            "Designs and runs the APIs, data stores and services behind applications.",
            ("Python", "SQL", "REST APIs", "Database Design", "Authentication", "Git", "Testing", "Docker"),
            ("Caching", "System Design", "Message Queues", "Linux", "Data Structures & Algorithms", "CI/CD"),
            (("A REST API with authentication, a relational schema, tests and a Docker setup", ("REST APIs", "SQL", "Authentication", "Testing", "Docker")),
             ("A URL shortener with caching and rate limiting, with a short design write-up", ("Caching", "System Design", "Database Design"))),
        ),
        GoalProfile(
            "frontend", "Frontend developer",
            "Builds accessible, responsive user interfaces that talk to APIs.",
            ("HTML", "CSS", "JavaScript", "React", "Responsive Design", "Accessibility", "Git"),
            ("TypeScript", "Next.js", "Tailwind CSS", "Testing", "REST APIs", "Redux"),
            (("A responsive, accessible dashboard that reads data from a public API", ("React", "Responsive Design", "Accessibility", "REST APIs")),
             ("A reusable component library with tests and documentation", ("React", "TypeScript", "Testing"))),
        ),
        GoalProfile(
            "data_analyst", "Data analyst",
            "Turns raw data into clean tables, charts and decisions.",
            ("Excel", "SQL", "Statistics", "Data Cleaning", "Data Visualization", "Python"),
            ("Pandas", "Power BI", "Tableau", "Communication"),
            (("Clean a public dataset and publish a dashboard with 3-5 written insights", ("Data Cleaning", "Data Visualization", "SQL")),
             ("An SQL case study answering business questions, with the queries explained", ("SQL", "Statistics", "Communication"))),
        ),
        GoalProfile(
            "data_scientist", "Data scientist",
            "Uses statistics and machine learning to answer questions with data.",
            ("Python", "Statistics", "SQL", "Pandas", "Data Visualization", "Machine Learning", "scikit-learn", "Model Evaluation"),
            ("NumPy", "Deep Learning", "Data Cleaning", "Communication", "Git"),
            (("An end-to-end prediction project: data cleaning, model comparison and an honest evaluation", ("Pandas", "Machine Learning", "scikit-learn", "Model Evaluation")),
             ("An exploratory analysis notebook with clear charts and conclusions", ("Statistics", "Data Visualization"))),
        ),
        GoalProfile(
            "ml_engineer", "Machine learning engineer",
            "Builds, deploys and maintains machine-learning models in production systems.",
            ("Python", "Machine Learning", "scikit-learn", "Deep Learning", "PyTorch", "Model Evaluation", "MLOps", "Docker"),
            ("SQL", "REST APIs", "Data Structures & Algorithms", "Git", "AWS", "Linux"),
            (("Train a model and serve it behind an API in a Docker container with basic monitoring", ("MLOps", "Docker", "REST APIs")),
             ("Reproduce a small published deep-learning result and document what differed", ("Deep Learning", "PyTorch", "Model Evaluation"))),
        ),
        GoalProfile(
            "ai_app_engineer", "AI application engineer",
            "Builds applications on top of large language models, retrieval and tools.",
            ("Python", "REST APIs", "LLMs", "Prompt Engineering", "RAG", "Vector Databases", "Git"),
            ("LangChain", "FastAPI", "Docker", "Testing", "Authentication", "NLP"),
            (("A document question-answering app with citations and an evaluation set of questions", ("RAG", "Vector Databases", "LLMs")),
             ("An API that uses an LLM with input validation, rate limits and logging", ("REST APIs", "LLMs", "Prompt Engineering"))),
        ),
        GoalProfile(
            "cloud_engineer", "Cloud engineer",
            "Designs, automates and operates infrastructure on cloud platforms.",
            ("Linux", "Networking", "AWS", "Docker", "CI/CD", "Terraform", "Bash"),
            ("Kubernetes", "Monitoring", "Python", "Azure", "GCP", "Security Fundamentals"),
            (("Deploy a small web app with infrastructure as code, CI/CD and monitoring", ("Terraform", "CI/CD", "AWS", "Monitoring")),
             ("Containerise two services and run them on Kubernetes locally", ("Docker", "Kubernetes"))),
        ),
        GoalProfile(
            "cybersecurity", "Cybersecurity professional",
            "Protects systems and data by finding and fixing weaknesses and responding to incidents.",
            ("Networking", "Linux", "Security Fundamentals", "Network Security", "Web Security", "Cryptography", "Python"),
            ("Penetration Testing", "SIEM", "Bash", "Operating Systems"),
            (("A home lab write-up: scan, find and fix vulnerabilities in a deliberately vulnerable app", ("Web Security", "Penetration Testing")),
             ("A log-analysis script that flags suspicious login patterns", ("Python", "SIEM"))),
        ),
    )
}

DEFAULT_WEEKS = 3  # per skill, an estimate only


def goal(key: str | None) -> GoalProfile | None:
    return GOALS.get(key or "")


def goal_catalogue() -> list[dict]:
    return [
        {"key": g.key, "title": g.title, "summary": g.summary, "core_skills": list(g.core),
         "supporting_skills": list(g.supporting), "source": REFERENCE_LABEL}
        for g in GOALS.values()
    ]
