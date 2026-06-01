"""
==========================================================
 HirePrep AI - Complete Placement Preparation Platform
 Single File Flask Application
 Run: python app.py
==========================================================
"""

# ==========================================================
# SECTION 1: IMPORTS & CONFIGURATION
# ==========================================================
import os
import re
import sys
import json
import time
import math
import random
import string
import threading
from io import StringIO
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Flask, render_template_string, request, redirect,
    url_for, session, flash, jsonify
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# MongoDB
from pymongo import MongoClient
from bson import ObjectId

# NLP Libraries
import nltk
from nltk.corpus import stopwords
from nltk.tokenize import word_tokenize, sent_tokenize

import spacy
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# PDF Processing
try:
    import PyPDF2
except ImportError:
    PyPDF2 = None
    print("[!] PyPDF2 not installed. PDF upload will be limited.")

# Download NLTK data quietly
for resource in ['punkt', 'punkt_tab', 'stopwords',
                 'averaged_perceptron_tagger', 'averaged_perceptron_tagger_eng']:
    nltk.download(resource, quiet=True)

# Load spaCy model
try:
    nlp_model = spacy.load("en_core_web_sm")
except OSError:
    print("[*] Downloading spaCy model en_core_web_sm ...")
    from spacy.cli import download
    download("en_core_web_sm")
    nlp_model = spacy.load("en_core_web_sm")

# ==========================================================
# SECTION 2: FLASK APP SETUP
# ==========================================================
app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'hireprep-ai-secret-key-change-in-production')
app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16 MB

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# ==========================================================
# SECTION 3: MONGODB SETUP WITH IN-MEMORY FALLBACK
# ==========================================================

class MockCollection:
    """Lightweight in-memory MongoDB-like collection for fallback."""
    def __init__(self):
        self._data = []
        self._counter = 0

    def insert_one(self, doc):
        self._counter += 1
        doc = dict(doc)
        doc['_id'] = str(self._counter)
        self._data.append(doc)
        return type('R', (), {'inserted_id': doc['_id']})()

    def find_one(self, query=None):
        query = query or {}
        for d in self._data:
            if all(d.get(k) == v for k, v in query.items()):
                return dict(d)
        return None

    def find(self, query=None):
        query = query or {}
        if not query:
            return [dict(d) for d in self._data]
        return [dict(d) for d in self._data
                if all(d.get(k) == v for k, v in query.items())]

    def update_one(self, query, update):
        for d in self._data:
            if all(d.get(k) == v for k, v in query.items()):
                if '$set' in update:
                    d.update(update['$set'])
                if '$push' in update:
                    for k, v in update['$push'].items():
                        d.setdefault(k, []).append(v)
                if '$inc' in update:
                    for k, v in update['$inc'].items():
                        d[k] = d.get(k, 0) + v
                return type('R', (), {'modified_count': 1})()
        return type('R', (), {'modified_count': 0})()

    def delete_one(self, query):
        for i, d in enumerate(self._data):
            if all(d.get(k) == v for k, v in query.items()):
                self._data.pop(i)
                return
    def count_documents(self, query=None):
        return len(self.find(query or {}))

    def create_index(self, *a, **kw):
        pass

# Attempt MongoDB connection
MONGO_URI = os.environ.get('MONGO_URI', 'mongodb://localhost:27017/')
try:
    mongo_client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=3000)
    mongo_client.server_info()
    db = mongo_client['hireprep_ai']
    users_col = db['users']
    resumes_col = db['resumes']
    scores_col = db['scores']
    reports_col = db['reports']
    recommendations_col = db['recommendations']
    users_col.create_index('username', unique=True)
    users_col.create_index('email', unique=True)
    USING_MONGO = True
    print("[OK] MongoDB connected successfully")
except Exception as e:
    print(f"[!!] MongoDB connection failed: {e}")
    print("[**] Running with in-memory storage (data resets on restart)")
    users_col = MockCollection()
    resumes_col = MockCollection()
    scores_col = MockCollection()
    reports_col = MockCollection()
    recommendations_col = MockCollection()
    USING_MONGO = False

# ==========================================================
# SECTION 4: CONSTANTS & DATA BANKS
# ==========================================================

TECH_SKILLS = [
    'python', 'java', 'javascript', 'typescript', 'c++', 'c#', 'c',
    'ruby', 'go', 'rust', 'swift', 'kotlin', 'php', 'scala', 'r',
    'sql', 'nosql', 'mongodb', 'postgresql', 'mysql', 'redis', 'elasticsearch',
    'html', 'css', 'react', 'angular', 'vue', 'svelte', 'nextjs', 'node',
    'express', 'django', 'flask', 'fastapi', 'spring', 'springboot',
    'docker', 'kubernetes', 'aws', 'azure', 'gcp', 'terraform', 'ansible',
    'jenkins', 'cicd', 'git', 'linux', 'nginx', 'apache',
    'machine learning', 'deep learning', 'tensorflow', 'pytorch', 'keras',
    'nlp', 'computer vision', 'data science', 'pandas', 'numpy', 'scipy',
    'scikit-learn', 'matplotlib', 'tableau', 'power bi',
    'rest', 'graphql', 'grpc', 'microservices', 'api',
    'agile', 'scrum', 'jira', 'devops', 'sre',
    'blockchain', 'solidity', 'web3',
    'figma', 'sketch', 'adobe xd', 'ui/ux',
    'selenium', 'cypress', 'jest', 'pytest', 'junit',
    'rabbitmq', 'kafka', 'celery',
    'oauth', 'jwt', 'encryption', 'cybersecurity',
]

SOFT_SKILLS = [
    'leadership', 'communication', 'teamwork', 'problem solving',
    'critical thinking', 'time management', 'adaptability', 'creativity',
    'collaboration', 'project management', 'public speaking', 'mentoring',
    'decision making', 'conflict resolution', 'negotiation', 'empathy',
]

INDUSTRY_SKILLS = {
    'Software Development': ['python', 'java', 'javascript', 'git', 'docker',
                             'sql', 'rest', 'agile', 'linux', 'cicd',
                             'react', 'node', 'aws', 'microservices', 'testing'],
    'Data Science': ['python', 'r', 'sql', 'machine learning', 'deep learning',
                     'pandas', 'numpy', 'tensorflow', 'tableau', 'statistics',
                     'data visualization', 'nlp', 'scikit-learn', 'big data', 'spark'],
    'Web Development': ['html', 'css', 'javascript', 'react', 'node', 'typescript',
                        'git', 'rest', 'sql', 'mongodb', 'docker', 'nextjs',
                        'responsive design', 'api', 'testing'],
    'DevOps': ['docker', 'kubernetes', 'aws', 'terraform', 'jenkins', 'linux',
               'git', 'cicd', 'ansible', 'monitoring', 'nginx', 'python',
               'bash', 'networking', 'security'],
    'Mobile Development': ['kotlin', 'swift', 'react native', 'flutter', 'dart',
                           'java', 'javascript', 'git', 'rest', 'firebase',
                           'ui/ux', 'agile', 'testing', 'sql', 'api'],
}

TECHNICAL_QUESTIONS = [
    {"q": "Explain the difference between a stack and a queue.", "category": "DSA",
     "keywords": ["LIFO", "FIFO", "push", "pop", "enqueue", "dequeue", "data structure"]},
    {"q": "What is the time complexity of binary search?", "category": "DSA",
     "keywords": ["O(log n)", "sorted", "divide", "conquer", "mid", "logarithmic"]},
    {"q": "Explain Object-Oriented Programming principles.", "category": "OOP",
     "keywords": ["encapsulation", "inheritance", "polymorphism", "abstraction", "class", "object"]},
    {"q": "What is normalization in databases?", "category": "DBMS",
     "keywords": ["1NF", "2NF", "3NF", "redundancy", "dependency", "normal form", "anomaly"]},
    {"q": "Describe the OSI model layers.", "category": "Networking",
     "keywords": ["physical", "data link", "network", "transport", "session", "presentation", "application"]},
    {"q": "What are closures in JavaScript?", "category": "Programming",
     "keywords": ["function", "scope", "lexical", "inner", "outer", "variable", "environment"]},
    {"q": "Explain the concept of virtual memory.", "category": "OS",
     "keywords": ["page", "swap", "physical", "logical", "address", "memory management", "paging"]},
    {"q": "What is a REST API and how does it work?", "category": "Web",
     "keywords": ["HTTP", "GET", "POST", "PUT", "DELETE", "stateless", "resource", "endpoint"]},
    {"q": "What are ACID properties in a database?", "category": "DBMS",
     "keywords": ["atomicity", "consistency", "isolation", "durability", "transaction"]},
    {"q": "Explain the difference between TCP and UDP.", "category": "Networking",
     "keywords": ["connection", "reliable", "unreliable", "handshake", "stream", "datagram", "protocol"]},
    {"q": "What is a hash table and how does it handle collisions?", "category": "DSA",
     "keywords": ["hash", "key", "value", "collision", "chaining", "probing", "bucket"]},
    {"q": "Explain the MVC architecture pattern.", "category": "Architecture",
     "keywords": ["model", "view", "controller", "separation", "concerns", "pattern"]},
    {"q": "What is multithreading and how does it differ from multiprocessing?", "category": "OS",
     "keywords": ["thread", "process", "concurrent", "parallel", "shared memory", "GIL"]},
    {"q": "Describe the CAP theorem.", "category": "Distributed Systems",
     "keywords": ["consistency", "availability", "partition tolerance", "distributed", "trade-off"]},
    {"q": "What is Docker and why is it used?", "category": "DevOps",
     "keywords": ["container", "image", "virtualization", "deployment", "isolation", "microservices"]},
]

HR_QUESTIONS = [
    {"q": "Tell me about yourself.", "category": "Introduction",
     "tips": "Structure: Present role, past experience, future goals. Keep it 60-90 seconds."},
    {"q": "Why should we hire you?", "category": "Motivation",
     "tips": "Match your skills to the job requirements. Give specific examples."},
    {"q": "What is your greatest strength?", "category": "Self-Assessment",
     "tips": "Pick a strength relevant to the role. Support with a brief story."},
    {"q": "What is your greatest weakness?", "category": "Self-Assessment",
     "tips": "Choose a genuine weakness and explain how you're improving it."},
    {"q": "Where do you see yourself in 5 years?", "category": "Goals",
     "tips": "Show ambition aligned with the company's growth trajectory."},
    {"q": "Describe a challenging situation and how you handled it.", "category": "Behavioral",
     "tips": "Use the STAR method: Situation, Task, Action, Result."},
    {"q": "Why do you want to work at this company?", "category": "Motivation",
     "tips": "Research the company. Mention specific values, projects, or culture fits."},
    {"q": "How do you handle pressure and tight deadlines?", "category": "Behavioral",
     "tips": "Give a concrete example. Mention prioritization and communication."},
    {"q": "Tell me about a time you worked in a team.", "category": "Teamwork",
     "tips": "Highlight your role, collaboration, conflict resolution, and outcome."},
    {"q": "What are your salary expectations?", "category": "Negotiation",
     "tips": "Research market rates. Give a range based on your experience level."},
    {"q": "Do you have any questions for us?", "category": "Closing",
     "tips": "Always have 2-3 thoughtful questions about the role, team, or growth."},
    {"q": "Describe a time you showed leadership.", "category": "Leadership",
     "tips": "Use STAR. Focus on initiative, decision-making, and team impact."},
]

CODING_CHALLENGES = [
    {
        "id": 1,
        "title": "Two Sum",
        "difficulty": "Easy",
        "description": "Given a list of integers `nums` and a target integer `target`, return the indices of the two numbers that add up to `target`. Assume exactly one solution exists.\n\nExample:\n  Input: nums = [2, 7, 11, 15], target = 9\n  Output: [0, 1]",
        "template": "def two_sum(nums, target):\n    # Write your solution here\n    pass\n\n# Test\nprint(two_sum([2, 7, 11, 15], 9))",
        "tests": [
            {"input": "[2,7,11,15], 9", "expected": "[0, 1]"},
            {"input": "[3,2,4], 6", "expected": "[1, 2]"},
        ]
    },
    {
        "id": 2,
        "title": "Reverse String",
        "difficulty": "Easy",
        "description": "Write a function that reverses a string in place.\n\nExample:\n  Input: 'hello'\n  Output: 'olleh'",
        "template": "def reverse_string(s):\n    # Write your solution here\n    pass\n\n# Test\nprint(reverse_string('hello'))",
        "tests": [
            {"input": "'hello'", "expected": "olleh"},
            {"input": "'world'", "expected": "dlrow"},
        ]
    },
    {
        "id": 3,
        "title": "FizzBuzz",
        "difficulty": "Easy",
        "description": "Print numbers 1 to n. For multiples of 3 print 'Fizz', for multiples of 5 print 'Buzz', for both print 'FizzBuzz'.\n\nExample:\n  Input: n = 5\n  Output: 1 2 Fizz 4 Buzz",
        "template": "def fizzbuzz(n):\n    # Write your solution here\n    pass\n\n# Test\nfizzbuzz(15)",
        "tests": [
            {"input": "5", "expected": "1\n2\nFizz\n4\nBuzz"},
        ]
    },
    {
        "id": 4,
        "title": "Palindrome Check",
        "difficulty": "Easy",
        "description": "Check whether a given string is a palindrome (reads the same forwards and backwards). Ignore case and non-alphanumeric characters.\n\nExample:\n  Input: 'A man, a plan, a canal: Panama'\n  Output: True",
        "template": "def is_palindrome(s):\n    # Write your solution here\n    pass\n\n# Test\nprint(is_palindrome('A man, a plan, a canal: Panama'))",
        "tests": [
            {"input": "'racecar'", "expected": "True"},
            {"input": "'hello'", "expected": "False"},
        ]
    },
    {
        "id": 5,
        "title": "Find Maximum Subarray Sum",
        "difficulty": "Medium",
        "description": "Given an integer array, find the contiguous subarray with the largest sum (Kadane's Algorithm).\n\nExample:\n  Input: [-2,1,-3,4,-1,2,1,-5,4]\n  Output: 6  (subarray [4,-1,2,1])",
        "template": "def max_subarray(nums):\n    # Write your solution here\n    pass\n\n# Test\nprint(max_subarray([-2,1,-3,4,-1,2,1,-5,4]))",
        "tests": [
            {"input": "[-2,1,-3,4,-1,2,1,-5,4]", "expected": "6"},
            {"input": "[1]", "expected": "1"},
        ]
    },
    {
        "id": 6,
        "title": "Valid Parentheses",
        "difficulty": "Medium",
        "description": "Given a string containing just '(', ')', '{', '}', '[' and ']', determine if the input string is valid. A string is valid if open brackets are closed by the same type and in correct order.\n\nExample:\n  Input: '({[]})'\n  Output: True",
        "template": "def is_valid(s):\n    # Write your solution here\n    pass\n\n# Test\nprint(is_valid('({[]})'))",
        "tests": [
            {"input": "'()'", "expected": "True"},
            {"input": "'(]'", "expected": "False"},
        ]
    },
]

RESUME_SECTIONS = ['education', 'experience', 'skills', 'projects', 'certifications',
                   'achievements', 'summary', 'objective', 'contact', 'languages']

# ==========================================================
# SECTION 5: NLP & HELPER FUNCTIONS
# ==========================================================

def login_required(f):
    """Decorator to require authentication on routes."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


def extract_text_from_pdf(file_path):
    """Extract text content from a PDF file."""
    if PyPDF2 is None:
        return ""
    text = ""
    try:
        with open(file_path, 'rb') as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"
    except Exception as e:
        print(f"PDF extraction error: {e}")
    return text.strip()


def extract_skills(text):
    """Extract technical and soft skills from text using NLP."""
    text_lower = text.lower()
    doc = nlp_model(text)

    found_tech = []
    for skill in TECH_SKILLS:
        pattern = r'\b' + re.escape(skill) + r'\b'
        if re.search(pattern, text_lower):
            found_tech.append(skill)

    found_soft = []
    for skill in SOFT_SKILLS:
        pattern = r'\b' + re.escape(skill) + r'\b'
        if re.search(pattern, text_lower):
            found_soft.append(skill)

    return {'technical': found_tech, 'soft': found_soft}


def detect_resume_sections(text):
    """Detect which standard resume sections are present."""
    text_lower = text.lower()
    found = {}
    section_patterns = {
        'education': r'education|academic|university|degree|bachelor|master|phd',
        'experience': r'experience|employment|work history|professional',
        'skills': r'skills|technical skills|competencies|proficiencies',
        'projects': r'projects|portfolio|personal projects',
        'certifications': r'certifications?|certificates?|licensed?',
        'achievements': r'achievements?|awards?|honors?|accomplishments?',
        'summary': r'summary|profile|about me|objective|overview',
        'contact': r'email|phone|address|linkedin|github',
    }
    for section, pattern in section_patterns.items():
        found[section] = bool(re.search(pattern, text_lower))
    return found


def calculate_ats_score(resume_text, job_description):
    """Calculate ATS compatibility score between resume and job description."""
    if not resume_text or not job_description:
        return {'score': 0, 'matched': [], 'missing': [], 'details': {}}

    stop = set(stopwords.words('english'))

    def tokenize(txt):
        return [w.lower() for w in word_tokenize(txt) if w.isalpha() and w.lower() not in stop]

    resume_tokens = tokenize(resume_text)
    jd_tokens = tokenize(job_description)

    # TF-IDF cosine similarity
    try:
        vectorizer = TfidfVectorizer()
        tfidf = vectorizer.fit_transform([resume_text.lower(), job_description.lower()])
        similarity = cosine_similarity(tfidf[0:1], tfidf[1:2])[0][0]
    except Exception:
        similarity = 0

    # Keyword matching
    jd_keywords = set(jd_tokens)
    resume_keywords = set(resume_tokens)
    matched = sorted(jd_keywords & resume_keywords)
    missing = sorted(jd_keywords - resume_keywords)

    # Skill matching
    resume_skills = extract_skills(resume_text)
    jd_skills = extract_skills(job_description)
    all_resume = set(resume_skills['technical'] + resume_skills['soft'])
    all_jd = set(jd_skills['technical'] + jd_skills['soft'])
    matched_skills = sorted(all_resume & all_jd)
    missing_skills = sorted(all_jd - all_resume)

    # Section detection
    sections = detect_resume_sections(resume_text)
    section_score = sum(sections.values()) / max(len(sections), 1) * 100

    # Combined score
    keyword_score = len(matched) / max(len(jd_keywords), 1) * 100
    skill_score = len(matched_skills) / max(len(all_jd), 1) * 100
    tfidf_score = similarity * 100

    final_score = int(
        keyword_score * 0.30 +
        skill_score * 0.30 +
        tfidf_score * 0.25 +
        section_score * 0.15
    )
    final_score = min(final_score, 100)

    return {
        'score': final_score,
        'keyword_score': round(keyword_score),
        'skill_score': round(skill_score),
        'tfidf_score': round(tfidf_score),
        'section_score': round(section_score),
        'matched_keywords': matched[:20],
        'missing_keywords': missing[:20],
        'matched_skills': matched_skills,
        'missing_skills': missing_skills,
        'sections_found': sections,
    }


def evaluate_answer(question_data, answer_text):
    """Evaluate an interview answer against expected keywords."""
    if not answer_text or not answer_text.strip():
        return {'score': 0, 'feedback': 'No answer provided.', 'matched': [], 'missed': []}

    answer_lower = answer_text.lower()
    keywords = question_data.get('keywords', [])

    matched = [kw for kw in keywords if kw.lower() in answer_lower]
    missed = [kw for kw in keywords if kw.lower() not in answer_lower]

    # Length analysis
    word_count = len(answer_text.split())
    length_score = min(word_count / 50, 1.0) * 20  # up to 20 points for length

    # Keyword coverage
    kw_score = (len(matched) / max(len(keywords), 1)) * 60  # up to 60 points

    # Coherence (sentence count, variety)
    sentences = sent_tokenize(answer_text)
    coherence_score = min(len(sentences) / 3, 1.0) * 20  # up to 20 points

    total = int(min(length_score + kw_score + coherence_score, 100))

    if total >= 80:
        feedback = "Excellent answer! You covered the key concepts thoroughly."
    elif total >= 60:
        feedback = "Good answer. Consider elaborating on a few more points."
    elif total >= 40:
        feedback = "Decent attempt. Try to include more technical depth."
    else:
        feedback = "Needs improvement. Review the core concepts and practice more."

    return {
        'score': total,
        'feedback': feedback,
        'matched': matched,
        'missed': missed,
        'word_count': word_count,
    }


def analyze_resume_quality(text):
    """Analyze resume quality and provide suggestions."""
    suggestions = []
    word_count = len(text.split())

    if word_count < 150:
        suggestions.append("Resume appears too short. Aim for 400-800 words.")
    elif word_count > 1200:
        suggestions.append("Resume may be too long. Keep it concise (1-2 pages).")

    sections = detect_resume_sections(text)
    for sec in ['education', 'experience', 'skills']:
        if not sections.get(sec):
            suggestions.append(f"Missing '{sec.title()}' section. Add it for completeness.")

    if not re.search(r'[\w.+-]+@[\w-]+\.[\w.]+', text):
        suggestions.append("No email address detected. Include your contact email.")
    if not re.search(r'\b\d{10}\b|\+\d{1,3}[\s-]?\d+', text):
        suggestions.append("No phone number detected. Include a contact number.")
    if 'linkedin' not in text.lower() and 'github' not in text.lower():
        suggestions.append("Consider adding your LinkedIn or GitHub profile links.")

    # Action verbs
    action_verbs = ['developed', 'designed', 'implemented', 'managed', 'led',
                    'created', 'built', 'improved', 'achieved', 'delivered',
                    'optimized', 'analyzed', 'collaborated', 'launched']
    found_verbs = [v for v in action_verbs if v in text.lower()]
    if len(found_verbs) < 3:
        suggestions.append("Use more action verbs (e.g., developed, implemented, optimized).")

    # Quantification
    if not re.search(r'\d+%|\d+\+|\$\d+', text):
        suggestions.append("Add quantifiable achievements (e.g., 'improved performance by 30%').")

    score = max(0, 100 - len(suggestions) * 10)
    return {'score': score, 'suggestions': suggestions, 'word_count': word_count,
            'sections': sections, 'action_verbs': found_verbs}


def generate_skill_gap(user_skills, target_industry):
    """Compare user skills against industry requirements."""
    required = INDUSTRY_SKILLS.get(target_industry, INDUSTRY_SKILLS['Software Development'])
    user_lower = [s.lower() for s in user_skills]
    matched = [s for s in required if s.lower() in user_lower]
    missing = [s for s in required if s.lower() not in user_lower]
    coverage = len(matched) / max(len(required), 1) * 100
    return {
        'matched': matched,
        'missing': missing,
        'coverage': round(coverage),
        'industry': target_industry,
        'total_required': len(required),
    }


def generate_roadmap(missing_skills, weeks=8):
    """Generate a weekly preparation roadmap based on missing skills."""
    if not missing_skills:
        return [{"week": 1, "focus": "Practice & Review",
                 "tasks": ["Review existing skills", "Build a portfolio project",
                           "Practice mock interviews"], "hours": 10}]

    roadmap = []
    skills_per_week = max(1, math.ceil(len(missing_skills) / weeks))

    for i in range(min(weeks, math.ceil(len(missing_skills) / skills_per_week))):
        chunk = missing_skills[i * skills_per_week:(i + 1) * skills_per_week]
        tasks = []
        for skill in chunk:
            tasks.append(f"Learn fundamentals of {skill}")
            tasks.append(f"Complete a hands-on project using {skill}")
            tasks.append(f"Solve 5 practice problems related to {skill}")
        roadmap.append({
            "week": i + 1,
            "focus": ", ".join(chunk).title(),
            "tasks": tasks,
            "hours": 10 + len(chunk) * 2,
        })

    # Always add a review week
    roadmap.append({
        "week": len(roadmap) + 1,
        "focus": "Review & Mock Interviews",
        "tasks": [
            "Revise all learned skills",
            "Take 3 mock interviews",
            "Refine your resume with new skills",
            "Practice coding challenges for 2 hours",
        ],
        "hours": 12,
    })
    return roadmap


def analyze_linkedin_text(text):
    """Analyze LinkedIn profile text for quality."""
    score_parts = {}
    suggestions = []
    text_lower = text.lower()

    # Headline check
    if len(text.split('\n')[0]) > 10:
        score_parts['headline'] = 15
    else:
        score_parts['headline'] = 5
        suggestions.append("Create a compelling headline with your role and key skills.")

    # Summary / About
    if len(text) > 200:
        score_parts['summary'] = 20
    elif len(text) > 80:
        score_parts['summary'] = 12
        suggestions.append("Expand your summary. Aim for 200-400 words.")
    else:
        score_parts['summary'] = 5
        suggestions.append("Add a detailed professional summary (200-400 words).")

    # Skills mentioned
    skills = extract_skills(text)
    skill_count = len(skills['technical']) + len(skills['soft'])
    score_parts['skills'] = min(skill_count * 3, 25)
    if skill_count < 5:
        suggestions.append("List more skills. Aim for 10+ relevant skills.")

    # Keywords & buzzwords
    buzzwords = ['passionate', 'innovative', 'results-driven', 'experienced',
                 'proven track record', 'team player']
    bw_found = sum(1 for b in buzzwords if b in text_lower)
    score_parts['keywords'] = min(bw_found * 4, 15)
    if bw_found < 2:
        suggestions.append("Use industry keywords and power phrases in your profile.")

    # Contact & links
    has_links = any(x in text_lower for x in ['github', 'portfolio', 'http', 'www'])
    score_parts['links'] = 10 if has_links else 0
    if not has_links:
        suggestions.append("Add links to your portfolio, GitHub, or personal website.")

    # Quantifiable results
    has_numbers = bool(re.search(r'\d+%|\d+ projects|\d+ years', text_lower))
    score_parts['quantified'] = 15 if has_numbers else 0
    if not has_numbers:
        suggestions.append("Add quantifiable achievements (e.g., '50% improvement').")

    total = min(sum(score_parts.values()), 100)
    return {'score': total, 'breakdown': score_parts, 'suggestions': suggestions,
            'skills': skills}


def calculate_placement_probability(user_id):
    """Calculate overall placement probability from all scores."""
    all_scores = scores_col.find({'user_id': user_id})
    score_map = {}
    for s in all_scores:
        stype = s.get('type', '')
        score_map.setdefault(stype, []).append(s.get('score', 0))

    factors = {}
    weights = {
        'resume': 0.15, 'ats': 0.20, 'interview': 0.20,
        'coding': 0.20, 'skills': 0.15, 'hr': 0.10
    }

    for factor, weight in weights.items():
        vals = score_map.get(factor, [])
        factors[factor] = {
            'score': round(sum(vals) / len(vals)) if vals else 0,
            'weight': weight,
            'attempts': len(vals),
        }

    weighted_sum = sum(f['score'] * f['weight'] for f in factors.values())
    total_weight = sum(f['weight'] for f in factors.values() if f['attempts'] > 0)
    probability = round(weighted_sum / total_weight) if total_weight > 0 else 0

    return {'probability': min(probability, 100), 'factors': factors}


def generate_recommendations(user_id):
    """Generate personalized recommendations based on user performance."""
    prob = calculate_placement_probability(user_id)
    recs = []

    for factor, data in prob['factors'].items():
        if data['attempts'] == 0:
            recs.append({
                'type': factor,
                'priority': 'high',
                'title': f'Complete {factor.replace("_", " ").title()} Assessment',
                'description': f'You have not attempted any {factor} assessments yet. Start now to track your progress.',
                'action': f'/{factor if factor != "skills" else "skillgap"}',
            })
        elif data['score'] < 50:
            recs.append({
                'type': factor,
                'priority': 'high',
                'title': f'Improve {factor.replace("_", " ").title()} Score',
                'description': f'Your {factor} score is {data["score"]}%. Focus on improving fundamentals.',
                'action': f'/{factor if factor != "skills" else "skillgap"}',
            })
        elif data['score'] < 75:
            recs.append({
                'type': factor,
                'priority': 'medium',
                'title': f'Practice More {factor.replace("_", " ").title()}',
                'description': f'Score: {data["score"]}%. A few more practice sessions will help.',
                'action': f'/{factor if factor != "skills" else "skillgap"}',
            })

    if prob['probability'] < 60:
        recs.insert(0, {
            'type': 'overall',
            'priority': 'high',
            'title': 'Generate a Study Roadmap',
            'description': 'Your placement readiness needs work. Create a personalized roadmap.',
            'action': '/roadmap',
        })

    return recs


def run_user_code(code, timeout=5):
    """Safely execute user-submitted code with a timeout."""
    result = {'output': '', 'error': '', 'success': False}

    def target():
        old_stdout = sys.stdout
        old_stderr = sys.stderr
        sys.stdout = captured_out = StringIO()
        sys.stderr = captured_err = StringIO()
        try:
            restricted = {
                '__builtins__': {
                    'print': print, 'range': range, 'len': len,
                    'int': int, 'float': float, 'str': str,
                    'list': list, 'dict': dict, 'set': set,
                    'tuple': tuple, 'bool': bool, 'type': type,
                    'sorted': sorted, 'reversed': reversed,
                    'enumerate': enumerate, 'zip': zip, 'map': map,
                    'filter': filter, 'sum': sum, 'min': min, 'max': max,
                    'abs': abs, 'round': round, 'pow': pow,
                    'True': True, 'False': False, 'None': None,
                    'isinstance': isinstance, 'input': lambda: '',
                }
            }
            exec(code, restricted)
            result['output'] = captured_out.getvalue()
            result['success'] = True
        except Exception as e:
            result['error'] = str(e)
        finally:
            sys.stdout = old_stdout
            sys.stderr = old_stderr

    thread = threading.Thread(target=target)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        result['error'] = 'Time Limit Exceeded (5 seconds)'
    return result


# ==========================================================
# SECTION 7: CSS STYLES
# ==========================================================

STYLES = """
/* ======= RESET & CUSTOM PROPERTIES ======= */
*, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

:root {
    --bg-primary: #06070a;
    --bg-secondary: #0c0f18;
    --bg-tertiary: #141824;
    --bg-card: rgba(14, 18, 30, 0.85);
    --bg-card-hover: rgba(22, 28, 45, 0.95);
    --bg-input: rgba(20, 25, 40, 0.6);
    --surface: #161b2e;
    --accent-1: #818cf8;
    --accent-1-dim: rgba(129, 140, 248, 0.15);
    --accent-2: #34d399;
    --accent-2-dim: rgba(52, 211, 153, 0.15);
    --accent-3: #f472b6;
    --accent-3-dim: rgba(244, 114, 182, 0.15);
    --accent-4: #fbbf24;
    --accent-4-dim: rgba(251, 191, 36, 0.15);
    --accent-5: #38bdf8;
    --accent-5-dim: rgba(56, 189, 248, 0.15);
    --text-primary: #e8ebf0;
    --text-secondary: #8892a8;
    --text-muted: #525d78;
    --border: rgba(148, 163, 184, 0.08);
    --border-hover: rgba(148, 163, 184, 0.18);
    --shadow-sm: 0 1px 3px rgba(0,0,0,0.3);
    --shadow: 0 4px 16px rgba(0,0,0,0.35);
    --shadow-lg: 0 12px 40px rgba(0,0,0,0.45);
    --glass: rgba(255,255,255,0.02);
    --glass-border: rgba(255,255,255,0.06);
    --radius: 12px;
    --radius-sm: 8px;
    --radius-lg: 16px;
    --radius-xl: 24px;
    --sidebar-width: 260px;
    --topbar-height: 64px;
    --ease: cubic-bezier(0.4, 0, 0.2, 1);
    --font: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    --danger: #ef4444;
    --success: #22c55e;
    --warning: #f59e0b;
}

[data-theme="light"] {
    --bg-primary: #f1f5f9;
    --bg-secondary: #ffffff;
    --bg-tertiary: #f8fafc;
    --bg-card: rgba(255,255,255,0.92);
    --bg-card-hover: rgba(255,255,255,1);
    --bg-input: rgba(241,245,249,0.8);
    --surface: #ffffff;
    --text-primary: #0f172a;
    --text-secondary: #475569;
    --text-muted: #94a3b8;
    --border: rgba(148,163,184,0.15);
    --border-hover: rgba(148,163,184,0.3);
    --shadow-sm: 0 1px 3px rgba(0,0,0,0.06);
    --shadow: 0 4px 16px rgba(0,0,0,0.06);
    --shadow-lg: 0 12px 40px rgba(0,0,0,0.1);
    --glass: rgba(0,0,0,0.01);
    --glass-border: rgba(0,0,0,0.05);
}

html { scroll-behavior: smooth; }

body {
    font-family: var(--font);
    background: var(--bg-primary);
    color: var(--text-primary);
    line-height: 1.6;
    -webkit-font-smoothing: antialiased;
    min-height: 100vh;
    overflow-x: hidden;
}

a { color: var(--accent-1); text-decoration: none; transition: color 0.2s var(--ease); }
a:hover { color: var(--accent-5); }

/* ======= SCROLLBAR ======= */
::-webkit-scrollbar { width: 6px; }
::-webkit-scrollbar-track { background: transparent; }
::-webkit-scrollbar-thumb { background: var(--text-muted); border-radius: 8px; }
::-webkit-scrollbar-thumb:hover { background: var(--text-secondary); }

/* ======= SIDEBAR ======= */
.sidebar {
    position: fixed; left: 0; top: 0;
    width: var(--sidebar-width); height: 100vh;
    background: linear-gradient(180deg, #0d1120 0%, #080b14 100%);
    border-right: 1px solid var(--glass-border);
    display: flex; flex-direction: column;
    z-index: 200;
    transition: transform 0.35s var(--ease);
    overflow: hidden;
}
[data-theme="light"] .sidebar {
    background: linear-gradient(180deg, #1e293b 0%, #0f172a 100%);
}

.sidebar-header {
    padding: 22px 24px;
    border-bottom: 1px solid rgba(255,255,255,0.06);
    flex-shrink: 0;
}
.sidebar-header h2 {
    font-size: 1.3rem; font-weight: 800;
    background: linear-gradient(135deg, #818cf8, #38bdf8);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
    background-clip: text; letter-spacing: -0.5px;
}
.sidebar-nav { flex: 1; overflow-y: auto; padding: 12px 0; }
.nav-group { margin-bottom: 6px; }
.nav-group-title {
    display: block; padding: 8px 24px 4px;
    font-size: 0.65rem; font-weight: 700; letter-spacing: 1.5px;
    color: rgba(255,255,255,0.25); text-transform: uppercase;
}
.nav-item {
    display: flex; align-items: center; gap: 12px;
    padding: 9px 24px; margin: 1px 8px; border-radius: 8px;
    font-size: 0.85rem; font-weight: 500;
    color: rgba(255,255,255,0.55);
    transition: all 0.2s var(--ease);
    text-decoration: none;
}
.nav-item i { width: 18px; text-align: center; font-size: 0.9rem; }
.nav-item:hover {
    background: rgba(255,255,255,0.05);
    color: rgba(255,255,255,0.9);
}
.nav-item.active {
    background: linear-gradient(135deg, rgba(129,140,248,0.18), rgba(56,189,248,0.08));
    color: #818cf8;
}
.nav-item.active i { color: #818cf8; }

/* ======= MAIN CONTENT ======= */
.main-content {
    margin-left: var(--sidebar-width);
    min-height: 100vh;
    transition: margin-left 0.35s var(--ease);
}

/* ======= TOPBAR ======= */
.topbar {
    position: sticky; top: 0; z-index: 100;
    height: var(--topbar-height);
    padding: 0 32px;
    display: flex; align-items: center; justify-content: space-between;
    background: rgba(6,7,10,0.75);
    backdrop-filter: blur(20px);
    border-bottom: 1px solid var(--border);
}
[data-theme="light"] .topbar { background: rgba(255,255,255,0.85); }

.topbar-title { font-size: 1.1rem; font-weight: 700; }
.topbar-actions { display: flex; align-items: center; gap: 12px; }

.sidebar-toggle {
    display: none; background: none; border: none;
    color: var(--text-primary); font-size: 1.2rem; cursor: pointer;
    padding: 8px; border-radius: 8px;
    transition: background 0.2s;
}
.sidebar-toggle:hover { background: var(--glass); }

.theme-toggle {
    background: var(--glass); border: 1px solid var(--glass-border);
    color: var(--text-secondary); width: 38px; height: 38px;
    border-radius: 10px; cursor: pointer; font-size: 1rem;
    display: flex; align-items: center; justify-content: center;
    transition: all 0.2s var(--ease);
}
.theme-toggle:hover {
    background: var(--accent-1-dim); color: var(--accent-1);
    border-color: var(--accent-1);
}

.user-info {
    display: flex; align-items: center; gap: 10px;
    font-size: 0.85rem; font-weight: 600;
    color: var(--text-secondary);
}
.btn-logout {
    color: var(--text-muted); font-size: 1rem;
    padding: 6px; border-radius: 6px;
    transition: all 0.2s;
}
.btn-logout:hover { color: var(--danger); background: rgba(239,68,68,0.1); }

/* ======= PAGE CONTENT ======= */
.page-content { padding: 28px 32px; max-width: 1400px; }

/* ======= CARDS ======= */
.card {
    background: var(--bg-card);
    border: 1px solid var(--glass-border);
    border-radius: var(--radius-lg);
    padding: 24px;
    transition: all 0.3s var(--ease);
    backdrop-filter: blur(12px);
    position: relative; overflow: hidden;
}
.card::before {
    content: ''; position: absolute; top: 0; left: 0; right: 0;
    height: 1px;
    background: linear-gradient(90deg, transparent, rgba(129,140,248,0.3), transparent);
    opacity: 0; transition: opacity 0.3s;
}
.card:hover::before { opacity: 1; }
.card:hover {
    border-color: var(--border-hover);
    box-shadow: var(--shadow);
    transform: translateY(-2px);
}
.card-header {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 16px;
}
.card-title { font-size: 1rem; font-weight: 700; }
.card-icon {
    width: 42px; height: 42px; border-radius: 12px;
    display: flex; align-items: center; justify-content: center;
    font-size: 1.1rem;
}

/* ======= GRID ======= */
.grid { display: grid; gap: 20px; }
.grid-2 { grid-template-columns: repeat(2, 1fr); }
.grid-3 { grid-template-columns: repeat(3, 1fr); }
.grid-4 { grid-template-columns: repeat(4, 1fr); }

/* ======= STAT CARDS ======= */
.stat-card {
    background: var(--bg-card);
    border: 1px solid var(--glass-border);
    border-radius: var(--radius-lg);
    padding: 22px;
    transition: all 0.3s var(--ease);
}
.stat-card:hover { border-color: var(--border-hover); transform: translateY(-2px); box-shadow: var(--shadow); }
.stat-card .stat-label { font-size: 0.78rem; color: var(--text-muted); font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
.stat-card .stat-value { font-size: 1.8rem; font-weight: 800; margin: 6px 0 2px; }
.stat-card .stat-change { font-size: 0.78rem; }
.stat-change.up { color: var(--accent-2); }
.stat-change.down { color: var(--danger); }

/* ======= BUTTONS ======= */
.btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 8px;
    padding: 10px 22px; border-radius: var(--radius-sm); font-size: 0.88rem;
    font-weight: 600; border: none; cursor: pointer;
    transition: all 0.25s var(--ease); font-family: var(--font);
    text-decoration: none;
}
.btn-primary {
    background: linear-gradient(135deg, #818cf8, #6366f1);
    color: #fff; box-shadow: 0 2px 12px rgba(99,102,241,0.3);
}
.btn-primary:hover { transform: translateY(-1px); box-shadow: 0 4px 20px rgba(99,102,241,0.45); color: #fff; }
.btn-secondary {
    background: var(--glass); color: var(--text-primary);
    border: 1px solid var(--border-hover);
}
.btn-secondary:hover { background: var(--accent-1-dim); border-color: var(--accent-1); color: var(--accent-1); }
.btn-success { background: linear-gradient(135deg, #34d399, #059669); color: #fff; }
.btn-danger { background: linear-gradient(135deg, #ef4444, #dc2626); color: #fff; }
.btn-sm { padding: 7px 14px; font-size: 0.8rem; }
.btn-lg { padding: 13px 28px; font-size: 0.95rem; }
.btn:disabled { opacity: 0.5; cursor: not-allowed; transform: none !important; }

/* ======= FORMS ======= */
.form-group { margin-bottom: 18px; }
.form-label {
    display: block; margin-bottom: 6px;
    font-size: 0.82rem; font-weight: 600; color: var(--text-secondary);
}
.form-control {
    width: 100%; padding: 11px 16px;
    background: var(--bg-input); color: var(--text-primary);
    border: 1px solid var(--border); border-radius: var(--radius-sm);
    font-size: 0.9rem; font-family: var(--font);
    transition: all 0.2s var(--ease); outline: none;
}
.form-control:focus {
    border-color: var(--accent-1);
    box-shadow: 0 0 0 3px var(--accent-1-dim);
}
.form-control::placeholder { color: var(--text-muted); }
textarea.form-control { min-height: 120px; resize: vertical; }
select.form-control { cursor: pointer; }

/* ======= FILE UPLOAD ======= */
.upload-zone {
    border: 2px dashed var(--border-hover); border-radius: var(--radius-lg);
    padding: 48px 24px; text-align: center;
    background: var(--glass); cursor: pointer;
    transition: all 0.3s var(--ease);
}
.upload-zone:hover, .upload-zone.dragover {
    border-color: var(--accent-1); background: var(--accent-1-dim);
}
.upload-zone i { font-size: 2.5rem; color: var(--accent-1); margin-bottom: 12px; }
.upload-zone p { color: var(--text-secondary); font-size: 0.9rem; }

/* ======= TAGS / BADGES ======= */
.tag {
    display: inline-flex; align-items: center; gap: 4px;
    padding: 4px 12px; border-radius: 20px;
    font-size: 0.75rem; font-weight: 600;
    background: var(--accent-1-dim); color: var(--accent-1);
    border: 1px solid rgba(129,140,248,0.2);
}
.tag.green { background: var(--accent-2-dim); color: var(--accent-2); border-color: rgba(52,211,153,0.2); }
.tag.pink { background: var(--accent-3-dim); color: var(--accent-3); border-color: rgba(244,114,182,0.2); }
.tag.yellow { background: var(--accent-4-dim); color: var(--accent-4); border-color: rgba(251,191,36,0.2); }
.tag.blue { background: var(--accent-5-dim); color: var(--accent-5); border-color: rgba(56,189,248,0.2); }
.tag.red { background: rgba(239,68,68,0.12); color: #ef4444; border-color: rgba(239,68,68,0.2); }

.badge-high { background: rgba(239,68,68,0.15); color: #ef4444; padding: 3px 10px; border-radius: 6px; font-size: 0.7rem; font-weight: 700; }
.badge-medium { background: rgba(251,191,36,0.15); color: #fbbf24; padding: 3px 10px; border-radius: 6px; font-size: 0.7rem; font-weight: 700; }
.badge-low { background: rgba(34,197,94,0.15); color: #22c55e; padding: 3px 10px; border-radius: 6px; font-size: 0.7rem; font-weight: 700; }

/* ======= PROGRESS ======= */
.progress-bar-track {
    width: 100%; height: 8px; background: var(--bg-tertiary);
    border-radius: 8px; overflow: hidden;
}
.progress-bar-fill {
    height: 100%; border-radius: 8px;
    background: linear-gradient(90deg, #818cf8, #38bdf8);
    transition: width 1s var(--ease);
}

/* ======= CIRCULAR GAUGE ======= */
.gauge-container { position: relative; width: 180px; height: 180px; margin: 0 auto; }
.gauge-svg { transform: rotate(-90deg); }
.gauge-bg { fill: none; stroke: var(--bg-tertiary); stroke-width: 10; }
.gauge-fill { fill: none; stroke-width: 10; stroke-linecap: round; transition: stroke-dashoffset 1.5s var(--ease); }
.gauge-text {
    position: absolute; top: 50%; left: 50%;
    transform: translate(-50%, -50%);
    text-align: center;
}
.gauge-value { font-size: 2.2rem; font-weight: 800; }
.gauge-label { font-size: 0.75rem; color: var(--text-muted); }

/* ======= TABLE ======= */
.data-table { width: 100%; border-collapse: collapse; }
.data-table th {
    text-align: left; padding: 12px 16px;
    font-size: 0.75rem; font-weight: 700; text-transform: uppercase;
    color: var(--text-muted); letter-spacing: 0.5px;
    border-bottom: 1px solid var(--border);
}
.data-table td {
    padding: 12px 16px; font-size: 0.88rem;
    border-bottom: 1px solid var(--border); color: var(--text-secondary);
}
.data-table tr:hover td { background: var(--glass); }

/* ======= ALERT / FLASH ======= */
.flash-messages { margin-bottom: 20px; }
.flash {
    padding: 12px 20px; border-radius: var(--radius-sm); margin-bottom: 8px;
    font-size: 0.88rem; font-weight: 500; display: flex; align-items: center; gap: 10px;
    animation: slideDown 0.3s var(--ease);
}
.flash.success { background: var(--accent-2-dim); color: var(--accent-2); border: 1px solid rgba(52,211,153,0.2); }
.flash.error, .flash.danger { background: rgba(239,68,68,0.12); color: #ef4444; border: 1px solid rgba(239,68,68,0.2); }
.flash.warning { background: var(--accent-4-dim); color: var(--accent-4); border: 1px solid rgba(251,191,36,0.2); }
.flash.info { background: var(--accent-5-dim); color: var(--accent-5); border: 1px solid rgba(56,189,248,0.2); }

/* ======= AUTH PAGES ======= */
.auth-body {
    min-height: 100vh;
    display: flex; align-items: center; justify-content: center;
    background: var(--bg-primary);
    position: relative; overflow: hidden;
}
.auth-body::before {
    content: ''; position: absolute; width: 600px; height: 600px;
    background: radial-gradient(circle, rgba(129,140,248,0.08), transparent 70%);
    top: -200px; right: -100px; pointer-events: none;
}
.auth-body::after {
    content: ''; position: absolute; width: 500px; height: 500px;
    background: radial-gradient(circle, rgba(56,189,248,0.06), transparent 70%);
    bottom: -200px; left: -100px; pointer-events: none;
}

.auth-wrapper {
    display: flex; width: 900px; max-width: 95vw;
    background: var(--bg-card);
    border: 1px solid var(--glass-border);
    border-radius: var(--radius-xl);
    overflow: hidden;
    box-shadow: var(--shadow-lg);
    backdrop-filter: blur(20px);
    animation: fadeIn 0.6s var(--ease);
}
.auth-side {
    flex: 1; padding: 60px 40px;
    background: linear-gradient(135deg, #0f172a, #1e1b4b);
    display: flex; flex-direction: column; justify-content: center;
    position: relative; overflow: hidden;
}
.auth-side::before {
    content: ''; position: absolute; width: 300px; height: 300px;
    background: radial-gradient(circle, rgba(129,140,248,0.15), transparent);
    top: -50px; right: -50px;
}
.auth-side h1 {
    font-size: 2rem; font-weight: 800; color: #fff; margin-bottom: 12px;
    letter-spacing: -0.5px;
}
.auth-side p { color: rgba(255,255,255,0.6); font-size: 0.95rem; line-height: 1.7; }
.auth-features { margin-top: 32px; }
.auth-feature {
    display: flex; align-items: center; gap: 12px;
    margin-bottom: 14px; color: rgba(255,255,255,0.7); font-size: 0.88rem;
}
.auth-feature i { color: #818cf8; font-size: 1rem; width: 20px; }

.auth-form-section {
    flex: 1; padding: 50px 40px;
    display: flex; flex-direction: column; justify-content: center;
}
.auth-form-section h2 { font-size: 1.5rem; font-weight: 800; margin-bottom: 6px; }
.auth-form-section .subtitle { color: var(--text-muted); font-size: 0.88rem; margin-bottom: 28px; }
.auth-form-section .form-control { margin-bottom: 0; }
.auth-form-section .form-group { margin-bottom: 16px; }
.auth-form-section .btn-primary { width: 100%; padding: 12px; margin-top: 4px; }
.auth-link { text-align: center; margin-top: 20px; font-size: 0.85rem; color: var(--text-muted); }
.auth-link a { color: var(--accent-1); font-weight: 600; }

/* ======= WELCOME BANNER ======= */
.welcome-banner {
    background: linear-gradient(135deg, rgba(129,140,248,0.12), rgba(56,189,248,0.08));
    border: 1px solid rgba(129,140,248,0.15);
    border-radius: var(--radius-xl); padding: 32px;
    margin-bottom: 24px;
}
.welcome-banner h1 { font-size: 1.5rem; font-weight: 800; margin-bottom: 6px; }
.welcome-banner p { color: var(--text-secondary); font-size: 0.9rem; }

/* ======= SECTION HEADERS ======= */
.section-header {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 20px;
}
.section-title { font-size: 1.15rem; font-weight: 700; }
.section-subtitle { font-size: 0.82rem; color: var(--text-muted); margin-top: 2px; }

/* ======= TABS ======= */
.tabs {
    display: flex; gap: 4px; margin-bottom: 24px;
    background: var(--bg-tertiary); border-radius: var(--radius-sm); padding: 4px;
    width: fit-content;
}
.tab-btn {
    padding: 8px 18px; border-radius: 6px; font-size: 0.82rem;
    font-weight: 600; border: none; cursor: pointer;
    background: transparent; color: var(--text-muted);
    transition: all 0.2s var(--ease); font-family: var(--font);
}
.tab-btn.active { background: var(--accent-1); color: #fff; }
.tab-btn:hover:not(.active) { color: var(--text-primary); }
.tab-content { display: none; animation: fadeIn 0.3s var(--ease); }
.tab-content.active { display: block; }

/* ======= CODE EDITOR ======= */
.code-editor-wrapper {
    border: 1px solid var(--glass-border); border-radius: var(--radius);
    overflow: hidden;
}
.code-editor {
    width: 100%; min-height: 300px; padding: 16px;
    background: #0d1117; color: #c9d1d9;
    font-family: 'JetBrains Mono', 'Fira Code', 'Consolas', monospace;
    font-size: 0.88rem; line-height: 1.6;
    border: none; outline: none; resize: vertical;
    tab-size: 4;
}
.code-output {
    padding: 16px; background: #161b22;
    border-top: 1px solid rgba(255,255,255,0.06);
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.82rem; color: var(--accent-2);
    max-height: 200px; overflow-y: auto;
    white-space: pre-wrap;
}
.code-output.error { color: var(--danger); }

/* ======= VOICE / EMOTION ======= */
.mic-btn {
    width: 80px; height: 80px; border-radius: 50%;
    background: linear-gradient(135deg, #818cf8, #6366f1);
    border: none; color: #fff; font-size: 1.8rem;
    cursor: pointer; transition: all 0.3s var(--ease);
    box-shadow: 0 4px 24px rgba(99,102,241,0.4);
}
.mic-btn:hover { transform: scale(1.08); }
.mic-btn.recording {
    background: linear-gradient(135deg, #ef4444, #dc2626);
    box-shadow: 0 4px 24px rgba(239,68,68,0.4);
    animation: pulse 1.5s infinite;
}

.webcam-container {
    position: relative; border-radius: var(--radius-lg);
    overflow: hidden; background: #000; max-width: 640px;
    margin: 0 auto;
}
.webcam-container video { width: 100%; display: block; }
.emotion-overlay {
    position: absolute; bottom: 0; left: 0; right: 0;
    padding: 16px; background: linear-gradient(transparent, rgba(0,0,0,0.8));
    color: #fff;
}

/* ======= ROADMAP ======= */
.timeline { position: relative; padding-left: 32px; }
.timeline::before {
    content: ''; position: absolute; left: 11px; top: 0; bottom: 0;
    width: 2px; background: var(--border-hover);
}
.timeline-item { position: relative; margin-bottom: 28px; }
.timeline-item::before {
    content: ''; position: absolute; left: -32px; top: 6px;
    width: 12px; height: 12px; border-radius: 50%;
    background: var(--accent-1); border: 3px solid var(--bg-primary);
    z-index: 1;
}
.timeline-item .card { margin-left: 0; }

/* ======= ANIMATIONS ======= */
@keyframes fadeIn { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }
@keyframes slideDown { from { opacity: 0; transform: translateY(-10px); } to { opacity: 1; transform: translateY(0); } }
@keyframes pulse { 0%, 100% { box-shadow: 0 0 0 0 rgba(239,68,68,0.4); } 50% { box-shadow: 0 0 0 15px rgba(239,68,68,0); } }
@keyframes spin { to { transform: rotate(360deg); } }

.fade-in { animation: fadeIn 0.5s var(--ease); }
.stagger-1 { animation-delay: 0.05s; }
.stagger-2 { animation-delay: 0.1s; }
.stagger-3 { animation-delay: 0.15s; }
.stagger-4 { animation-delay: 0.2s; }

/* ======= QUICK ACTIONS ======= */
.quick-actions { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 12px; }
.quick-action {
    display: flex; flex-direction: column; align-items: center; gap: 10px;
    padding: 20px 12px; background: var(--bg-card); border: 1px solid var(--glass-border);
    border-radius: var(--radius); text-align: center;
    transition: all 0.3s var(--ease); text-decoration: none; color: var(--text-primary);
}
.quick-action i { font-size: 1.4rem; }
.quick-action span { font-size: 0.78rem; font-weight: 600; }
.quick-action:hover { border-color: var(--accent-1); transform: translateY(-3px); box-shadow: var(--shadow); color: var(--text-primary); }

/* ======= RESPONSIVE ======= */
@media (max-width: 1024px) {
    .grid-4 { grid-template-columns: repeat(2, 1fr); }
    .grid-3 { grid-template-columns: repeat(2, 1fr); }
}
@media (max-width: 768px) {
    .sidebar { transform: translateX(-100%); }
    .sidebar.open { transform: translateX(0); }
    .main-content { margin-left: 0; }
    .sidebar-toggle { display: flex !important; }
    .page-content { padding: 20px 16px; }
    .grid-4, .grid-3, .grid-2 { grid-template-columns: 1fr; }
    .auth-wrapper { flex-direction: column; }
    .auth-side { padding: 32px 24px; }
    .auth-form-section { padding: 32px 24px; }
    .topbar { padding: 0 16px; }
    .welcome-banner { padding: 20px; }
    .welcome-banner h1 { font-size: 1.2rem; }
}

/* ======= MISC ======= */
.empty-state { text-align: center; padding: 48px 24px; color: var(--text-muted); }
.empty-state i { font-size: 3rem; margin-bottom: 16px; opacity: 0.3; }
.empty-state p { font-size: 0.9rem; }
.divider { height: 1px; background: var(--border); margin: 24px 0; }
.text-accent { color: var(--accent-1); }
.text-success { color: var(--accent-2); }
.text-danger { color: var(--danger); }
.text-warning { color: var(--accent-4); }
.text-muted { color: var(--text-muted); }
.text-sm { font-size: 0.82rem; }
.text-center { text-align: center; }
.mb-0 { margin-bottom: 0; }
.mb-1 { margin-bottom: 8px; }
.mb-2 { margin-bottom: 16px; }
.mb-3 { margin-bottom: 24px; }
.mt-2 { margin-top: 16px; }
.mt-3 { margin-top: 24px; }
.d-flex { display: flex; }
.gap-2 { gap: 16px; }
.gap-1 { gap: 8px; }
.flex-wrap { flex-wrap: wrap; }
.align-center { align-items: center; }
.justify-between { justify-content: space-between; }
.w-full { width: 100%; }
.tags-container { display: flex; flex-wrap: wrap; gap: 6px; }
.chart-container { position: relative; max-width: 100%; }
.score-big { font-size: 3rem; font-weight: 900; line-height: 1; }

/* Overlay for mobile sidebar */
.sidebar-overlay {
    display: none; position: fixed; inset: 0; z-index: 150;
    background: rgba(0,0,0,0.5); backdrop-filter: blur(4px);
}
.sidebar-overlay.show { display: block; }

/* Interview timer */
.timer-display {
    font-size: 2rem; font-weight: 800; font-variant-numeric: tabular-nums;
    color: var(--accent-1); text-align: center;
}
.timer-display.warning { color: var(--accent-4); }
.timer-display.danger { color: var(--danger); }

/* Loading spinner */
.spinner { width: 32px; height: 32px; border: 3px solid var(--border); border-top-color: var(--accent-1); border-radius: 50%; animation: spin 0.8s linear infinite; margin: 16px auto; }
"""

# ==========================================================
# SECTION 8: COMMON JAVASCRIPT
# ==========================================================

COMMON_JS = """
// Theme toggle
function toggleTheme() {
    const html = document.documentElement;
    const current = html.getAttribute('data-theme');
    const next = current === 'dark' ? 'light' : 'dark';
    html.setAttribute('data-theme', next);
    localStorage.setItem('hireprep-theme', next);
    const icon = document.getElementById('theme-icon');
    if (icon) icon.className = next === 'dark' ? 'fas fa-moon' : 'fas fa-sun';
}
// Apply saved theme
(function() {
    const saved = localStorage.getItem('hireprep-theme');
    if (saved) {
        document.documentElement.setAttribute('data-theme', saved);
        const icon = document.getElementById('theme-icon');
        if (icon) icon.className = saved === 'dark' ? 'fas fa-moon' : 'fas fa-sun';
    }
})();

// Sidebar toggle (mobile)
function toggleSidebar() {
    document.getElementById('sidebar').classList.toggle('open');
    document.getElementById('sidebar-overlay').classList.toggle('show');
}
function closeSidebar() {
    document.getElementById('sidebar').classList.remove('open');
    document.getElementById('sidebar-overlay').classList.remove('show');
}

// Auto-dismiss flash messages
document.addEventListener('DOMContentLoaded', function() {
    document.querySelectorAll('.flash').forEach(function(el) {
        setTimeout(function() { el.style.opacity = '0'; el.style.transform = 'translateY(-10px)';
            setTimeout(function() { el.remove(); }, 300);
        }, 4000);
    });
});

// Tabs
function openTab(tabGroup, tabName) {
    document.querySelectorAll('[data-tab-group=\"' + tabGroup + '\"]').forEach(function(el) {
        el.classList.remove('active');
    });
    document.querySelectorAll('[data-tab-btn=\"' + tabGroup + '\"]').forEach(function(el) {
        el.classList.remove('active');
    });
    var tabEl = document.getElementById('tab-' + tabName);
    if (tabEl) tabEl.classList.add('active');
    var btnEl = document.getElementById('btn-' + tabName);
    if (btnEl) btnEl.classList.add('active');
}

// Simple counter animation
function animateCount(el, target, duration) {
    duration = duration || 1200;
    var start = 0;
    var startTime = null;
    function step(timestamp) {
        if (!startTime) startTime = timestamp;
        var progress = Math.min((timestamp - startTime) / duration, 1);
        el.textContent = Math.floor(progress * target);
        if (progress < 1) requestAnimationFrame(step);
        else el.textContent = target;
    }
    requestAnimationFrame(step);
}
document.addEventListener('DOMContentLoaded', function() {
    document.querySelectorAll('[data-count]').forEach(function(el) {
        animateCount(el, parseInt(el.getAttribute('data-count')));
    });
});

// File upload drag & drop
function setupUploadZone(zoneId, inputId) {
    var zone = document.getElementById(zoneId);
    var input = document.getElementById(inputId);
    if (!zone || !input) return;

    zone.addEventListener('click', function() { input.click(); });
    zone.addEventListener('dragover', function(e) { e.preventDefault(); zone.classList.add('dragover'); });
    zone.addEventListener('dragleave', function() { zone.classList.remove('dragover'); });
    zone.addEventListener('drop', function(e) {
        e.preventDefault(); zone.classList.remove('dragover');
        input.files = e.dataTransfer.files;
        if (input.files.length) zone.querySelector('p').textContent = input.files[0].name;
    });
    input.addEventListener('change', function() {
        if (input.files.length) zone.querySelector('p').textContent = input.files[0].name;
    });
}
"""

# ==========================================================
# SECTION 9: SIDEBAR & PAGE BUILDER FUNCTIONS
# ==========================================================

NAV_GROUPS = [
    ('MAIN', [
        ('dashboard', 'Dashboard', 'fa-th-large'),
    ]),
    ('ANALYSIS', [
        ('resume', 'Resume Analyzer', 'fa-file-alt'),
        ('ats', 'ATS Score', 'fa-bullseye'),
        ('skillgap', 'Skill Gap', 'fa-puzzle-piece'),
        ('linkedin', 'LinkedIn Analyzer', 'fa-linkedin'),
    ]),
    ('PRACTICE', [
        ('interview', 'Mock Interview', 'fa-comments'),
        ('voice', 'Voice Interview', 'fa-microphone'),
        ('hr', 'HR Simulator', 'fa-user-tie'),
        ('coding', 'Coding Round', 'fa-code'),
    ]),
    ('AI TOOLS', [
        ('emotion', 'Emotion Detection', 'fa-face-smile'),
        ('placement', 'Placement Score', 'fa-chart-pie'),
        ('roadmap', 'AI Roadmap', 'fa-road'),
        ('recommend', 'Recommendations', 'fa-lightbulb'),
    ]),
    ('REPORTS', [
        ('performance', 'Performance', 'fa-chart-bar'),
    ]),
]


def _build_sidebar(active):
    """Build sidebar HTML with the given active page highlighted."""
    html = '<nav class="sidebar" id="sidebar"><div class="sidebar-header"><h2>HirePrep AI</h2></div><div class="sidebar-nav">'
    for group_name, items in NAV_GROUPS:
        html += '<div class="nav-group"><span class="nav-group-title">' + group_name + '</span>'
        for pid, label, icon in items:
            ac = ' active' if pid == active else ''
            ic = 'fab' if icon == 'fa-linkedin' else 'fas'
            html += '<a href="/' + pid + '" class="nav-item' + ac + '"><i class="' + ic + ' ' + icon + '"></i><span>' + label + '</span></a>'
        html += '</div>'
    html += '</div></nav>'
    return html


def render_page(title, active, content_template, extra_head='', extra_scripts='', **kwargs):
    """Render a full app page with sidebar, topbar, and content."""
    username = session.get('username', 'User')
    sidebar = _build_sidebar(active)

    full = ('<!DOCTYPE html><html lang="en" data-theme="dark"><head>'
            '<meta charset="UTF-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1.0">'
            '<title>' + title + ' - HirePrep AI</title>'
            '<link rel="preconnect" href="https://fonts.googleapis.com">'
            '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800;900&display=swap" rel="stylesheet">'
            '<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css">'
            '<style>' + STYLES + '</style>'
            + extra_head +
            '</head><body>'
            '<div class="sidebar-overlay" id="sidebar-overlay" onclick="closeSidebar()"></div>'
            + sidebar +
            '<main class="main-content">'
            '<header class="topbar">'
            '<button class="sidebar-toggle" onclick="toggleSidebar()"><i class="fas fa-bars"></i></button>'
            '<div class="topbar-title">' + title + '</div>'
            '<div class="topbar-actions">'
            '<button class="theme-toggle" onclick="toggleTheme()" title="Toggle theme"><i class="fas fa-moon" id="theme-icon"></i></button>'
            '<div class="user-info"><span>' + username + '</span>'
            '<a href="/logout" class="btn-logout" title="Logout"><i class="fas fa-sign-out-alt"></i></a>'
            '</div></div></header>'
            '<div class="page-content">'
            '<div class="flash-messages">'
            '{% for cat, msg in get_flashed_messages(with_categories=true) %}'
            '<div class="flash {{ cat }}"><i class="fas '
            '{% if cat == "success" %}fa-check-circle'
            '{% elif cat == "error" or cat == "danger" %}fa-exclamation-circle'
            '{% elif cat == "warning" %}fa-exclamation-triangle'
            '{% else %}fa-info-circle{% endif %}"></i>{{ msg }}</div>'
            '{% endfor %}</div>'
            + content_template +
            '</div></main>'
            '<script>' + COMMON_JS + '</script>'
            + extra_scripts +
            '</body></html>')

    return render_template_string(full, **kwargs)


def render_auth_page(title, content_template, **kwargs):
    """Render an authentication page (no sidebar)."""
    full = ('<!DOCTYPE html><html lang="en" data-theme="dark"><head>'
            '<meta charset="UTF-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1.0">'
            '<title>' + title + ' - HirePrep AI</title>'
            '<link rel="preconnect" href="https://fonts.googleapis.com">'
            '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800;900&display=swap" rel="stylesheet">'
            '<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css">'
            '<style>' + STYLES + '</style>'
            '</head><body class="auth-body">'
            '<div class="flash-messages" style="position:fixed;top:20px;right:20px;z-index:9999;width:360px;">'
            '{% for cat, msg in get_flashed_messages(with_categories=true) %}'
            '<div class="flash {{ cat }}"><i class="fas '
            '{% if cat == "success" %}fa-check-circle'
            '{% elif cat == "error" %}fa-exclamation-circle'
            '{% else %}fa-info-circle{% endif %}"></i>{{ msg }}</div>'
            '{% endfor %}</div>'
            + content_template +
            '<script>' + COMMON_JS + '</script>'
            '</body></html>')

    return render_template_string(full, **kwargs)


# ==========================================================
# SECTION 10: PAGE CONTENT TEMPLATES
# ==========================================================

# ---------- LOGIN ----------
LOGIN_CONTENT = """
<div class="auth-wrapper fade-in">
    <div class="auth-side">
        <h1>Welcome Back</h1>
        <p>Sign in to continue your placement preparation journey. Track progress, practice interviews, and ace your next opportunity.</p>
        <div class="auth-features">
            <div class="auth-feature"><i class="fas fa-chart-line"></i> Real-time progress analytics</div>
            <div class="auth-feature"><i class="fas fa-brain"></i> AI-powered mock interviews</div>
            <div class="auth-feature"><i class="fas fa-file-alt"></i> Smart resume analysis</div>
            <div class="auth-feature"><i class="fas fa-code"></i> Live coding challenges</div>
            <div class="auth-feature"><i class="fas fa-road"></i> Personalized study roadmaps</div>
        </div>
    </div>
    <div class="auth-form-section">
        <h2>Sign In</h2>
        <p class="subtitle">Enter your credentials to access your dashboard</p>
        <form method="POST" action="/login">
            <div class="form-group">
                <label class="form-label">Username</label>
                <input type="text" name="username" class="form-control" placeholder="Enter your username" required>
            </div>
            <div class="form-group">
                <label class="form-label">Password</label>
                <input type="password" name="password" class="form-control" placeholder="Enter your password" required>
            </div>
            <button type="submit" class="btn btn-primary btn-lg">Sign In <i class="fas fa-arrow-right"></i></button>
        </form>
        <p class="auth-link">Don't have an account? <a href="/register">Create one</a></p>
    </div>
</div>
"""

# ---------- REGISTER ----------
REGISTER_CONTENT = """
<div class="auth-wrapper fade-in">
    <div class="auth-side">
        <h1>Get Started</h1>
        <p>Create your free account and unlock the complete placement preparation toolkit powered by AI.</p>
        <div class="auth-features">
            <div class="auth-feature"><i class="fas fa-shield-alt"></i> Free forever — no credit card</div>
            <div class="auth-feature"><i class="fas fa-robot"></i> 15+ AI-powered tools</div>
            <div class="auth-feature"><i class="fas fa-chart-pie"></i> Detailed performance analytics</div>
            <div class="auth-feature"><i class="fas fa-user-graduate"></i> Industry-ready preparation</div>
        </div>
    </div>
    <div class="auth-form-section">
        <h2>Create Account</h2>
        <p class="subtitle">Fill in your details to register</p>
        <form method="POST" action="/register">
            <div class="form-group">
                <label class="form-label">Full Name</label>
                <input type="text" name="fullname" class="form-control" placeholder="John Doe" required>
            </div>
            <div class="form-group">
                <label class="form-label">Username</label>
                <input type="text" name="username" class="form-control" placeholder="johndoe" required>
            </div>
            <div class="form-group">
                <label class="form-label">Email</label>
                <input type="email" name="email" class="form-control" placeholder="john@example.com" required>
            </div>
            <div class="form-group">
                <label class="form-label">Password</label>
                <input type="password" name="password" class="form-control" placeholder="Min. 6 characters" required minlength="6">
            </div>
            <button type="submit" class="btn btn-primary btn-lg">Create Account <i class="fas fa-user-plus"></i></button>
        </form>
        <p class="auth-link">Already have an account? <a href="/login">Sign in</a></p>
    </div>
</div>
"""

# ---------- DASHBOARD ----------
DASHBOARD_CONTENT = """
<div class="welcome-banner fade-in">
    <h1>Welcome back, {{ username }} <span style="font-size:1.3rem;">&#x1F44B;</span></h1>
    <p>Here's your placement preparation overview. Keep pushing — consistency is key.</p>
</div>

<div class="grid grid-4 mb-3">
    <div class="stat-card fade-in stagger-1">
        <div class="stat-label">Resume Score</div>
        <div class="stat-value text-accent" data-count="{{ stats.resume }}">0</div>
        <div class="stat-change up"><i class="fas fa-arrow-up"></i> out of 100</div>
    </div>
    <div class="stat-card fade-in stagger-2">
        <div class="stat-label">ATS Score</div>
        <div class="stat-value" style="color:var(--accent-2)" data-count="{{ stats.ats }}">0</div>
        <div class="stat-change up"><i class="fas fa-arrow-up"></i> out of 100</div>
    </div>
    <div class="stat-card fade-in stagger-3">
        <div class="stat-label">Interview Score</div>
        <div class="stat-value" style="color:var(--accent-3)" data-count="{{ stats.interview }}">0</div>
        <div class="stat-change up"><i class="fas fa-arrow-up"></i> out of 100</div>
    </div>
    <div class="stat-card fade-in stagger-4">
        <div class="stat-label">Coding Score</div>
        <div class="stat-value" style="color:var(--accent-4)" data-count="{{ stats.coding }}">0</div>
        <div class="stat-change up"><i class="fas fa-arrow-up"></i> out of 100</div>
    </div>
</div>

<div class="grid grid-2 mb-3">
    <div class="card fade-in">
        <div class="card-header">
            <span class="card-title">Placement Probability</span>
            <span class="card-icon" style="background:var(--accent-1-dim);color:var(--accent-1)"><i class="fas fa-chart-pie"></i></span>
        </div>
        <div class="gauge-container">
            <svg class="gauge-svg" viewBox="0 0 180 180" width="180" height="180">
                <circle class="gauge-bg" cx="90" cy="90" r="75"></circle>
                <circle class="gauge-fill" cx="90" cy="90" r="75"
                    stroke="url(#gaugeGrad)"
                    stroke-dasharray="471"
                    stroke-dashoffset="{{ 471 - (471 * placement_prob / 100) }}">
                </circle>
                <defs>
                    <linearGradient id="gaugeGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                        <stop offset="0%" style="stop-color:#818cf8"/>
                        <stop offset="100%" style="stop-color:#38bdf8"/>
                    </linearGradient>
                </defs>
            </svg>
            <div class="gauge-text">
                <div class="gauge-value" data-count="{{ placement_prob }}">0</div>
                <div class="gauge-label">Placement Ready</div>
            </div>
        </div>
    </div>
    <div class="card fade-in">
        <div class="card-header">
            <span class="card-title">Quick Actions</span>
        </div>
        <div class="quick-actions">
            <a href="/resume" class="quick-action"><i class="fas fa-file-alt" style="color:var(--accent-1)"></i><span>Analyze Resume</span></a>
            <a href="/ats" class="quick-action"><i class="fas fa-bullseye" style="color:var(--accent-2)"></i><span>ATS Check</span></a>
            <a href="/interview" class="quick-action"><i class="fas fa-comments" style="color:var(--accent-3)"></i><span>Mock Interview</span></a>
            <a href="/coding" class="quick-action"><i class="fas fa-code" style="color:var(--accent-4)"></i><span>Coding Round</span></a>
            <a href="/skillgap" class="quick-action"><i class="fas fa-puzzle-piece" style="color:var(--accent-5)"></i><span>Skill Gap</span></a>
            <a href="/roadmap" class="quick-action"><i class="fas fa-road" style="color:var(--accent-2)"></i><span>Roadmap</span></a>
        </div>
    </div>
</div>

<div class="card fade-in">
    <div class="card-header">
        <span class="card-title">Recent Activity</span>
        <a href="/performance" class="btn btn-secondary btn-sm">View All</a>
    </div>
    {% if recent_scores %}
    <table class="data-table">
        <thead><tr><th>Type</th><th>Score</th><th>Date</th></tr></thead>
        <tbody>
        {% for s in recent_scores %}
        <tr>
            <td style="text-transform:capitalize;font-weight:600;">{{ s.type }}</td>
            <td>
                <div class="d-flex align-center gap-1">
                    <div class="progress-bar-track" style="width:100px;">
                        <div class="progress-bar-fill" style="width:{{ s.score }}%;"></div>
                    </div>
                    <span class="text-sm">{{ s.score }}%</span>
                </div>
            </td>
            <td class="text-muted text-sm">{{ s.get('created_at', 'N/A') }}</td>
        </tr>
        {% endfor %}
        </tbody>
    </table>
    {% else %}
    <div class="empty-state">
        <i class="fas fa-inbox"></i>
        <p>No activity yet. Start by analyzing your resume or taking a mock interview!</p>
    </div>
    {% endif %}
</div>
"""

# ---------- RESUME ANALYZER ----------
RESUME_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">Resume Analyzer</h2>
        <p class="section-subtitle">Upload your resume for AI-powered analysis and suggestions</p>
    </div>
</div>

{% if not result %}
<div class="card fade-in">
    <form method="POST" enctype="multipart/form-data" id="resume-form">
        <div class="upload-zone" id="upload-zone">
            <i class="fas fa-cloud-upload-alt"></i>
            <p>Drop your PDF resume here or click to browse</p>
            <span class="text-muted text-sm" style="margin-top:8px;display:block;">Supports PDF files up to 16MB</span>
        </div>
        <input type="file" name="resume" id="resume-input" accept=".pdf,.txt" style="display:none;" required>
        <div style="margin-top:16px;display:flex;gap:12px;align-items:center;">
            <button type="submit" class="btn btn-primary"><i class="fas fa-search"></i> Analyze Resume</button>
            <span class="text-muted text-sm" id="file-name-display"></span>
        </div>
    </form>
</div>
<script>setupUploadZone('upload-zone','resume-input');</script>

{% else %}
<div class="grid grid-3 mb-3">
    <div class="stat-card fade-in">
        <div class="stat-label">Overall Score</div>
        <div class="stat-value text-accent" data-count="{{ result.score }}">0</div>
        <div class="progress-bar-track mt-2"><div class="progress-bar-fill" style="width:{{ result.score }}%"></div></div>
    </div>
    <div class="stat-card fade-in stagger-1">
        <div class="stat-label">Word Count</div>
        <div class="stat-value" style="color:var(--accent-5)">{{ result.word_count }}</div>
    </div>
    <div class="stat-card fade-in stagger-2">
        <div class="stat-label">Action Verbs Found</div>
        <div class="stat-value" style="color:var(--accent-2)">{{ result.action_verbs|length }}</div>
    </div>
</div>

<div class="grid grid-2 mb-3">
    <div class="card fade-in">
        <div class="card-header"><span class="card-title"><i class="fas fa-laptop-code" style="color:var(--accent-1);margin-right:8px;"></i>Technical Skills</span></div>
        <div class="tags-container">
        {% for s in skills.technical %}<span class="tag">{{ s }}</span>{% endfor %}
        {% if not skills.technical %}<span class="text-muted text-sm">No technical skills detected</span>{% endif %}
        </div>
    </div>
    <div class="card fade-in">
        <div class="card-header"><span class="card-title"><i class="fas fa-users" style="color:var(--accent-2);margin-right:8px;"></i>Soft Skills</span></div>
        <div class="tags-container">
        {% for s in skills.soft %}<span class="tag green">{{ s }}</span>{% endfor %}
        {% if not skills.soft %}<span class="text-muted text-sm">No soft skills detected</span>{% endif %}
        </div>
    </div>
</div>

<div class="grid grid-2 mb-3">
    <div class="card fade-in">
        <div class="card-header"><span class="card-title"><i class="fas fa-clipboard-check" style="color:var(--accent-4);margin-right:8px;"></i>Sections Detected</span></div>
        {% for sec, found in result.sections.items() %}
        <div style="display:flex;align-items:center;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--border);">
            <span style="text-transform:capitalize;font-weight:500;">{{ sec }}</span>
            {% if found %}<span class="tag green"><i class="fas fa-check"></i> Found</span>{% else %}<span class="tag red"><i class="fas fa-times"></i> Missing</span>{% endif %}
        </div>
        {% endfor %}
    </div>
    <div class="card fade-in">
        <div class="card-header"><span class="card-title"><i class="fas fa-lightbulb" style="color:var(--accent-3);margin-right:8px;"></i>Suggestions</span></div>
        {% for sug in result.suggestions %}
        <div style="display:flex;align-items:flex-start;gap:10px;padding:10px 0;border-bottom:1px solid var(--border);">
            <i class="fas fa-exclamation-circle" style="color:var(--accent-4);margin-top:3px;"></i>
            <span class="text-sm">{{ sug }}</span>
        </div>
        {% endfor %}
        {% if not result.suggestions %}
        <p class="text-success text-sm"><i class="fas fa-check-circle"></i> Your resume looks great! No major issues found.</p>
        {% endif %}
    </div>
</div>

<a href="/resume" class="btn btn-secondary"><i class="fas fa-redo"></i> Analyze Another</a>
{% endif %}
"""

# ---------- ATS SCORE ----------
ATS_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">ATS Score Generator</h2>
        <p class="section-subtitle">Check how well your resume matches a job description</p>
    </div>
</div>

{% if not result %}
<div class="card fade-in">
    <form method="POST" enctype="multipart/form-data">
        <div class="grid grid-2">
            <div>
                <div class="form-group">
                    <label class="form-label">Upload Resume (PDF)</label>
                    <div class="upload-zone" id="ats-upload" style="padding:32px 16px;">
                        <i class="fas fa-file-pdf" style="font-size:1.8rem;"></i>
                        <p>Click to upload resume</p>
                    </div>
                    <input type="file" name="resume" id="ats-input" accept=".pdf,.txt" style="display:none;" required>
                </div>
            </div>
            <div>
                <div class="form-group">
                    <label class="form-label">Job Description</label>
                    <textarea name="job_description" class="form-control" rows="8" placeholder="Paste the full job description here..." required></textarea>
                </div>
            </div>
        </div>
        <button type="submit" class="btn btn-primary btn-lg"><i class="fas fa-bullseye"></i> Calculate ATS Score</button>
    </form>
</div>
<script>setupUploadZone('ats-upload','ats-input');</script>

{% else %}
<div class="grid grid-4 mb-3">
    <div class="stat-card fade-in">
        <div class="stat-label">ATS Score</div>
        <div class="stat-value text-accent" data-count="{{ result.score }}">0</div>
        <div class="progress-bar-track mt-2"><div class="progress-bar-fill" style="width:{{ result.score }}%"></div></div>
    </div>
    <div class="stat-card fade-in stagger-1">
        <div class="stat-label">Keyword Match</div>
        <div class="stat-value" style="color:var(--accent-2)" data-count="{{ result.keyword_score }}">0</div>
    </div>
    <div class="stat-card fade-in stagger-2">
        <div class="stat-label">Skill Match</div>
        <div class="stat-value" style="color:var(--accent-3)" data-count="{{ result.skill_score }}">0</div>
    </div>
    <div class="stat-card fade-in stagger-3">
        <div class="stat-label">Similarity</div>
        <div class="stat-value" style="color:var(--accent-5)" data-count="{{ result.tfidf_score }}">0</div>
    </div>
</div>

<div class="grid grid-2 mb-3">
    <div class="card fade-in">
        <div class="card-header"><span class="card-title"><i class="fas fa-check-circle" style="color:var(--accent-2);margin-right:8px;"></i>Matched Skills</span></div>
        <div class="tags-container">
        {% for s in result.matched_skills %}<span class="tag green">{{ s }}</span>{% endfor %}
        {% if not result.matched_skills %}<span class="text-muted text-sm">No skills matched</span>{% endif %}
        </div>
    </div>
    <div class="card fade-in">
        <div class="card-header"><span class="card-title"><i class="fas fa-times-circle" style="color:var(--danger);margin-right:8px;"></i>Missing Skills</span></div>
        <div class="tags-container">
        {% for s in result.missing_skills %}<span class="tag red">{{ s }}</span>{% endfor %}
        {% if not result.missing_skills %}<span class="text-muted text-sm">No missing skills — great coverage!</span>{% endif %}
        </div>
    </div>
</div>

<div class="card fade-in mb-3">
    <div class="card-header"><span class="card-title">Matched Keywords (Top 20)</span></div>
    <div class="tags-container">
    {% for k in result.matched_keywords %}<span class="tag blue">{{ k }}</span>{% endfor %}
    </div>
</div>

<a href="/ats" class="btn btn-secondary"><i class="fas fa-redo"></i> Check Another</a>
{% endif %}
"""

# ---------- MOCK INTERVIEW ----------
INTERVIEW_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">AI Mock Interview</h2>
        <p class="section-subtitle">Practice with AI-generated questions and get instant feedback</p>
    </div>
</div>

{% if not question %}
<div class="card fade-in mb-3">
    <div class="card-header"><span class="card-title">Select Interview Type</span></div>
    <form method="POST">
        <div class="grid grid-3 mb-3">
            <label style="cursor:pointer;">
                <input type="radio" name="type" value="technical" checked style="display:none;" id="r-tech">
                <div class="quick-action" id="q-tech" onclick="document.getElementById('r-tech').checked=true;highlightType(this);" style="border-color:var(--accent-1);">
                    <i class="fas fa-laptop-code" style="color:var(--accent-1)"></i>
                    <span>Technical</span>
                </div>
            </label>
            <label style="cursor:pointer;">
                <input type="radio" name="type" value="hr" style="display:none;" id="r-hr">
                <div class="quick-action" id="q-hr" onclick="document.getElementById('r-hr').checked=true;highlightType(this);">
                    <i class="fas fa-user-tie" style="color:var(--accent-3)"></i>
                    <span>HR / Behavioral</span>
                </div>
            </label>
            <label style="cursor:pointer;">
                <input type="radio" name="type" value="mixed" style="display:none;" id="r-mix">
                <div class="quick-action" id="q-mix" onclick="document.getElementById('r-mix').checked=true;highlightType(this);">
                    <i class="fas fa-random" style="color:var(--accent-4)"></i>
                    <span>Mixed</span>
                </div>
            </label>
        </div>
        <button type="submit" class="btn btn-primary btn-lg"><i class="fas fa-play"></i> Start Interview</button>
    </form>
</div>
<script>
function highlightType(el) {
    document.querySelectorAll('.quick-action').forEach(function(e){e.style.borderColor='var(--glass-border)';});
    el.style.borderColor='var(--accent-1)';
}
</script>

{% else %}
<div class="grid grid-3 mb-3">
    <div class="stat-card fade-in">
        <div class="stat-label">Category</div>
        <div style="font-size:1.1rem;font-weight:700;margin-top:6px;text-transform:capitalize;">{{ question.category }}</div>
    </div>
    <div class="stat-card fade-in stagger-1">
        <div class="stat-label">Question {{ q_num }} of {{ q_total }}</div>
        <div class="progress-bar-track mt-2"><div class="progress-bar-fill" style="width:{{ (q_num / q_total * 100)|int }}%"></div></div>
    </div>
    <div class="stat-card fade-in stagger-2">
        <div class="stat-label">Time Remaining</div>
        <div class="timer-display" id="timer">05:00</div>
    </div>
</div>

<div class="card fade-in mb-3">
    <div class="card-header"><span class="card-title">Question</span></div>
    <p style="font-size:1.1rem;font-weight:600;line-height:1.6;margin-bottom:8px;">{{ question.q }}</p>
    {% if question.get('tips') %}<p class="text-muted text-sm"><i class="fas fa-lightbulb" style="color:var(--accent-4);"></i> Tip: {{ question.tips }}</p>{% endif %}
</div>

<div class="card fade-in">
    <form method="POST" action="/api/evaluate-answer">
        <input type="hidden" name="q_index" value="{{ q_index }}">
        <input type="hidden" name="q_type" value="{{ q_type }}">
        <div class="form-group">
            <label class="form-label">Your Answer</label>
            <textarea name="answer" class="form-control" rows="8" placeholder="Type your answer here... Be detailed and specific." required></textarea>
        </div>
        <div class="d-flex gap-1">
            <button type="submit" class="btn btn-primary"><i class="fas fa-paper-plane"></i> Submit Answer</button>
            <a href="/interview" class="btn btn-secondary">Exit Interview</a>
        </div>
    </form>
</div>

<script>
(function(){
    var totalSec = 300;
    var timerEl = document.getElementById('timer');
    var interval = setInterval(function(){
        totalSec--;
        if(totalSec <= 0){ clearInterval(interval); timerEl.textContent = '00:00'; timerEl.classList.add('danger'); return; }
        var m = Math.floor(totalSec/60), s = totalSec%60;
        timerEl.textContent = String(m).padStart(2,'0')+':'+String(s).padStart(2,'0');
        if(totalSec<=60) timerEl.classList.add('danger');
        else if(totalSec<=120) timerEl.classList.add('warning');
    }, 1000);
})();
</script>
{% endif %}

{% if evaluation %}
<div class="card fade-in mb-3" style="border-color:var(--accent-1);">
    <div class="card-header">
        <span class="card-title"><i class="fas fa-star" style="color:var(--accent-4);margin-right:8px;"></i>Evaluation Result</span>
        <span class="score-big text-accent">{{ evaluation.score }}%</span>
    </div>
    <p style="margin-bottom:16px;">{{ evaluation.feedback }}</p>
    <div class="grid grid-2">
        <div>
            <p class="form-label" style="margin-bottom:8px;">Keywords Covered</p>
            <div class="tags-container">
            {% for k in evaluation.matched %}<span class="tag green">{{ k }}</span>{% endfor %}
            </div>
        </div>
        <div>
            <p class="form-label" style="margin-bottom:8px;">Keywords Missed</p>
            <div class="tags-container">
            {% for k in evaluation.missed %}<span class="tag red">{{ k }}</span>{% endfor %}
            </div>
        </div>
    </div>
    <div class="divider"></div>
    <a href="/interview" class="btn btn-primary"><i class="fas fa-redo"></i> Practice Again</a>
</div>
{% endif %}
"""

# ---------- VOICE INTERVIEW ----------
VOICE_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">Voice Interview</h2>
        <p class="section-subtitle">Practice answering questions using your voice with speech-to-text</p>
    </div>
</div>

<div class="grid grid-2 mb-3">
    <div class="card fade-in">
        <div class="card-header"><span class="card-title">Question</span></div>
        <p id="voice-question" style="font-size:1.05rem;font-weight:600;line-height:1.7;">
            {{ question.q }}
        </p>
        <div style="margin-top:12px;">
            <button class="btn btn-secondary btn-sm" onclick="nextVoiceQ()"><i class="fas fa-forward"></i> Next Question</button>
        </div>
    </div>
    <div class="card fade-in text-center">
        <div class="card-header"><span class="card-title">Voice Recorder</span></div>
        <div style="padding:24px 0;">
            <button class="mic-btn" id="mic-btn" onclick="toggleRecording()">
                <i class="fas fa-microphone" id="mic-icon"></i>
            </button>
            <p class="text-muted text-sm mt-2" id="mic-status">Click to start recording</p>
        </div>
    </div>
</div>

<div class="card fade-in mb-3">
    <div class="card-header"><span class="card-title">Transcription</span></div>
    <div id="transcript-box" style="min-height:100px;padding:16px;background:var(--bg-input);border-radius:var(--radius-sm);color:var(--text-secondary);font-size:0.95rem;line-height:1.7;">
        Your speech will appear here...
    </div>
    <div style="margin-top:16px;">
        <button class="btn btn-primary" onclick="submitVoiceAnswer()"><i class="fas fa-paper-plane"></i> Evaluate Answer</button>
    </div>
</div>

<div class="card fade-in" id="voice-result" style="display:none;border-color:var(--accent-1);">
    <div class="card-header"><span class="card-title">Evaluation</span></div>
    <div id="voice-eval-content"></div>
</div>

<script>
var voiceQuestions = {{ questions | tojson }};
var currentVQ = 0;
var recognition = null;
var isRecording = false;
var transcript = '';

function nextVoiceQ() {
    currentVQ = (currentVQ + 1) % voiceQuestions.length;
    document.getElementById('voice-question').textContent = voiceQuestions[currentVQ].q;
    document.getElementById('transcript-box').textContent = 'Your speech will appear here...';
    transcript = '';
    document.getElementById('voice-result').style.display='none';
}

function toggleRecording() {
    if (!('webkitSpeechRecognition' in window) && !('SpeechRecognition' in window)) {
        alert('Speech recognition not supported. Please use Chrome or Edge.');
        return;
    }
    if (isRecording) { stopRecording(); return; }
    var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    recognition = new SR();
    recognition.continuous = true;
    recognition.interimResults = true;
    recognition.lang = 'en-US';
    transcript = '';
    recognition.onresult = function(e) {
        var t = '';
        for (var i = 0; i < e.results.length; i++) t += e.results[i][0].transcript;
        transcript = t;
        document.getElementById('transcript-box').textContent = t;
    };
    recognition.onerror = function(e) {
        document.getElementById('mic-status').textContent = 'Error: ' + e.error;
        stopRecording();
    };
    recognition.start();
    isRecording = true;
    document.getElementById('mic-btn').classList.add('recording');
    document.getElementById('mic-icon').className = 'fas fa-stop';
    document.getElementById('mic-status').textContent = 'Recording... Click to stop';
}
function stopRecording() {
    if (recognition) recognition.stop();
    isRecording = false;
    document.getElementById('mic-btn').classList.remove('recording');
    document.getElementById('mic-icon').className = 'fas fa-microphone';
    document.getElementById('mic-status').textContent = 'Click to start recording';
}

function submitVoiceAnswer() {
    if (!transcript.trim()) { alert('Please record your answer first.'); return; }
    fetch('/api/evaluate-answer', {
        method:'POST',
        headers:{'Content-Type':'application/x-www-form-urlencoded'},
        body:'answer='+encodeURIComponent(transcript)+'&q_index='+currentVQ+'&q_type=technical&ajax=1'
    }).then(function(r){return r.json();}).then(function(data){
        var html = '<div class="d-flex justify-between align-center mb-2"><span class="score-big text-accent">'+data.score+'%</span></div>';
        html += '<p>'+data.feedback+'</p>';
        html += '<div class="tags-container mt-2">';
        data.matched.forEach(function(k){html+='<span class="tag green">'+k+'</span>';});
        data.missed.forEach(function(k){html+='<span class="tag red">'+k+'</span>';});
        html += '</div>';
        document.getElementById('voice-eval-content').innerHTML=html;
        document.getElementById('voice-result').style.display='block';
    });
}
</script>
"""

# ---------- EMOTION DETECTION ----------
EMOTION_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">Emotion Detection</h2>
        <p class="section-subtitle">Analyze your facial expressions during mock interviews using your webcam</p>
    </div>
</div>

<div class="grid grid-2 mb-3">
    <div class="card fade-in">
        <div class="card-header"><span class="card-title">Webcam Feed</span></div>
        <div class="webcam-container">
            <video id="webcam-video" autoplay muted playsinline></video>
            <canvas id="emotion-canvas" style="position:absolute;top:0;left:0;width:100%;height:100%;"></canvas>
            <div class="emotion-overlay" id="emotion-overlay">
                <p id="emotion-text" style="font-weight:700;font-size:1.1rem;">No face detected</p>
            </div>
        </div>
        <div style="margin-top:16px;display:flex;gap:12px;">
            <button class="btn btn-primary" id="start-cam-btn" onclick="startCamera()"><i class="fas fa-video"></i> Start Camera</button>
            <button class="btn btn-danger" id="stop-cam-btn" onclick="stopCamera()" style="display:none;"><i class="fas fa-stop"></i> Stop</button>
        </div>
    </div>
    <div class="card fade-in">
        <div class="card-header"><span class="card-title">Emotion Analysis</span></div>
        <div id="emotion-bars">
            <div class="mb-2">
                <div class="d-flex justify-between mb-1"><span class="text-sm">Neutral</span><span class="text-sm text-muted" id="e-neutral">0%</span></div>
                <div class="progress-bar-track"><div class="progress-bar-fill" id="bar-neutral" style="width:0%;background:var(--accent-5);"></div></div>
            </div>
            <div class="mb-2">
                <div class="d-flex justify-between mb-1"><span class="text-sm">Happy</span><span class="text-sm text-muted" id="e-happy">0%</span></div>
                <div class="progress-bar-track"><div class="progress-bar-fill" id="bar-happy" style="width:0%;background:var(--accent-2);"></div></div>
            </div>
            <div class="mb-2">
                <div class="d-flex justify-between mb-1"><span class="text-sm">Sad</span><span class="text-sm text-muted" id="e-sad">0%</span></div>
                <div class="progress-bar-track"><div class="progress-bar-fill" id="bar-sad" style="width:0%;background:var(--accent-3);"></div></div>
            </div>
            <div class="mb-2">
                <div class="d-flex justify-between mb-1"><span class="text-sm">Angry</span><span class="text-sm text-muted" id="e-angry">0%</span></div>
                <div class="progress-bar-track"><div class="progress-bar-fill" id="bar-angry" style="width:0%;background:var(--danger);"></div></div>
            </div>
            <div class="mb-2">
                <div class="d-flex justify-between mb-1"><span class="text-sm">Surprised</span><span class="text-sm text-muted" id="e-surprised">0%</span></div>
                <div class="progress-bar-track"><div class="progress-bar-fill" id="bar-surprised" style="width:0%;background:var(--accent-4);"></div></div>
            </div>
            <div class="mb-2">
                <div class="d-flex justify-between mb-1"><span class="text-sm">Fearful</span><span class="text-sm text-muted" id="e-fearful">0%</span></div>
                <div class="progress-bar-track"><div class="progress-bar-fill" id="bar-fearful" style="width:0%;background:var(--accent-1);"></div></div>
            </div>
        </div>
        <div class="divider"></div>
        <div class="card-header"><span class="card-title">Interview Tips</span></div>
        <div id="emotion-tips">
            <p class="text-sm text-muted">Start your camera to receive real-time confidence and expression feedback.</p>
        </div>
    </div>
</div>

<script src="https://cdn.jsdelivr.net/npm/face-api.js@0.22.2/dist/face-api.min.js"></script>
<script>
var camStream = null;
var emotionInterval = null;
var modelsLoaded = false;

async function loadModels() {
    var MODEL_URL = 'https://cdn.jsdelivr.net/npm/@vladmandic/face-api@1.7.2/model/';
    try {
        await faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL);
        await faceapi.nets.faceExpressionNet.loadFromUri(MODEL_URL);
        modelsLoaded = true;
    } catch(err) {
        console.log('Face-API model loading error:', err);
        document.getElementById('emotion-tips').innerHTML = '<p class="text-sm text-warning">Could not load face detection models. Showing simulated data.</p>';
    }
}
loadModels();

async function startCamera() {
    try {
        camStream = await navigator.mediaDevices.getUserMedia({video:{width:640,height:480}});
        document.getElementById('webcam-video').srcObject = camStream;
        document.getElementById('start-cam-btn').style.display='none';
        document.getElementById('stop-cam-btn').style.display='inline-flex';
        if (modelsLoaded) runEmotionDetection();
        else runSimulated();
    } catch(e) {
        alert('Could not access camera: '+e.message);
    }
}
function stopCamera() {
    if(camStream) camStream.getTracks().forEach(function(t){t.stop();});
    if(emotionInterval) clearInterval(emotionInterval);
    document.getElementById('start-cam-btn').style.display='inline-flex';
    document.getElementById('stop-cam-btn').style.display='none';
}

function runEmotionDetection() {
    var video = document.getElementById('webcam-video');
    emotionInterval = setInterval(async function(){
        var detections = await faceapi.detectSingleFace(video, new faceapi.TinyFaceDetectorOptions()).withFaceExpressions();
        if(detections) {
            var exp = detections.expressions;
            updateEmotionUI(exp);
        } else {
            document.getElementById('emotion-text').textContent = 'No face detected';
        }
    }, 500);
}

function runSimulated() {
    emotionInterval = setInterval(function(){
        var exp = {neutral:Math.random()*0.5+0.3, happy:Math.random()*0.3, sad:Math.random()*0.1, angry:Math.random()*0.05, surprised:Math.random()*0.1, fearful:Math.random()*0.05};
        updateEmotionUI(exp);
    }, 1000);
}

function updateEmotionUI(exp) {
    var emotions = ['neutral','happy','sad','angry','surprised','fearful'];
    var dominant = 'neutral', maxVal = 0;
    emotions.forEach(function(e){
        var val = Math.round((exp[e]||0)*100);
        var barEl = document.getElementById('bar-'+e);
        var textEl = document.getElementById('e-'+e);
        if(barEl) barEl.style.width = val+'%';
        if(textEl) textEl.textContent = val+'%';
        if((exp[e]||0) > maxVal) { maxVal = exp[e]; dominant = e; }
    });
    document.getElementById('emotion-text').textContent = 'Dominant: '+dominant.charAt(0).toUpperCase()+dominant.slice(1)+' ('+Math.round(maxVal*100)+'%)';
    var tips = {
        neutral:'Good composure. Maintain steady eye contact.',
        happy:'Great positive energy! Keep smiling naturally.',
        sad:'Try to project more confidence. Sit upright.',
        angry:'Relax your facial muscles. Take a deep breath.',
        surprised:'Stay composed. Practice your reactions.',
        fearful:'You seem nervous. Deep breathing can help calm your nerves.'
    };
    document.getElementById('emotion-tips').innerHTML = '<p class="text-sm" style="color:var(--accent-2);"><i class="fas fa-lightbulb" style="margin-right:6px;"></i>'+tips[dominant]+'</p>';
}
</script>
"""

# ---------- PLACEMENT PROBABILITY ----------
PLACEMENT_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">Placement Probability Score</h2>
        <p class="section-subtitle">AI-calculated readiness score based on all your assessments</p>
    </div>
</div>

<div class="grid grid-2 mb-3">
    <div class="card fade-in text-center" style="padding:40px;">
        <div class="gauge-container" style="width:200px;height:200px;">
            <svg class="gauge-svg" viewBox="0 0 200 200" width="200" height="200">
                <circle class="gauge-bg" cx="100" cy="100" r="85" stroke-width="12"></circle>
                <circle class="gauge-fill" cx="100" cy="100" r="85" stroke-width="12"
                    stroke="url(#plGrad)"
                    stroke-dasharray="534"
                    stroke-dashoffset="{{ 534 - (534 * data.probability / 100) }}">
                </circle>
                <defs><linearGradient id="plGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                    <stop offset="0%" style="stop-color:#818cf8"/><stop offset="100%" style="stop-color:#34d399"/>
                </linearGradient></defs>
            </svg>
            <div class="gauge-text">
                <div class="gauge-value" style="font-size:2.8rem;" data-count="{{ data.probability }}">0</div>
                <div class="gauge-label">Placement Ready</div>
            </div>
        </div>
        <p class="text-muted text-sm mt-3">Based on {{ total_attempts }} total assessments</p>
    </div>

    <div class="card fade-in">
        <div class="card-header"><span class="card-title">Factor Breakdown</span></div>
        {% for factor, info in data.factors.items() %}
        <div style="margin-bottom:14px;">
            <div class="d-flex justify-between align-center mb-1">
                <span class="text-sm" style="text-transform:capitalize;font-weight:600;">{{ factor }}</span>
                <span class="text-sm text-muted">{{ info.score }}% ({{ info.attempts }} attempts)</span>
            </div>
            <div class="progress-bar-track">
                <div class="progress-bar-fill" style="width:{{ info.score }}%;
                    {% if info.score >= 70 %}background:linear-gradient(90deg,#34d399,#059669);
                    {% elif info.score >= 40 %}background:linear-gradient(90deg,#fbbf24,#f59e0b);
                    {% else %}background:linear-gradient(90deg,#ef4444,#dc2626);{% endif %}">
                </div>
            </div>
        </div>
        {% endfor %}
    </div>
</div>

<div class="card fade-in">
    <div class="card-header"><span class="card-title"><i class="fas fa-lightbulb" style="color:var(--accent-4);margin-right:8px;"></i>Recommendations</span></div>
    {% if data.probability < 40 %}
    <p>Your placement readiness is below average. Focus on completing assessments in all categories and practice daily.</p>
    {% elif data.probability < 70 %}
    <p>You're making good progress! Identify your weakest areas from the breakdown above and dedicate extra practice time to them.</p>
    {% else %}
    <p>Excellent preparation! You're well-positioned for placement. Keep practicing to maintain your edge.</p>
    {% endif %}
</div>
"""

# ---------- SKILL GAP ANALYSIS ----------
SKILLGAP_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">Skill Gap Analysis</h2>
        <p class="section-subtitle">Compare your skills against industry requirements</p>
    </div>
</div>

{% if not result %}
<div class="card fade-in">
    <form method="POST">
        <div class="form-group">
            <label class="form-label">Your Skills (comma-separated)</label>
            <textarea name="user_skills" class="form-control" rows="3" placeholder="python, javascript, react, sql, docker..." required></textarea>
        </div>
        <div class="form-group">
            <label class="form-label">Target Industry</label>
            <select name="industry" class="form-control">
                {% for ind in industries %}<option value="{{ ind }}">{{ ind }}</option>{% endfor %}
            </select>
        </div>
        <button type="submit" class="btn btn-primary"><i class="fas fa-search"></i> Analyze Skills</button>
    </form>
</div>

{% else %}
<div class="grid grid-3 mb-3">
    <div class="stat-card fade-in">
        <div class="stat-label">Skill Coverage</div>
        <div class="stat-value text-accent" data-count="{{ result.coverage }}">0</div>
        <span class="text-sm text-muted">%</span>
    </div>
    <div class="stat-card fade-in stagger-1">
        <div class="stat-label">Skills Matched</div>
        <div class="stat-value" style="color:var(--accent-2)">{{ result.matched|length }}</div>
    </div>
    <div class="stat-card fade-in stagger-2">
        <div class="stat-label">Skills Missing</div>
        <div class="stat-value" style="color:var(--danger)">{{ result.missing|length }}</div>
    </div>
</div>

<div class="grid grid-2 mb-3">
    <div class="card fade-in">
        <div class="card-header"><span class="card-title"><i class="fas fa-check" style="color:var(--accent-2);margin-right:8px;"></i>Matched Skills</span></div>
        <div class="tags-container">
        {% for s in result.matched %}<span class="tag green">{{ s }}</span>{% endfor %}
        </div>
    </div>
    <div class="card fade-in">
        <div class="card-header"><span class="card-title"><i class="fas fa-exclamation-triangle" style="color:var(--accent-4);margin-right:8px;"></i>Missing Skills to Learn</span></div>
        <div class="tags-container">
        {% for s in result.missing %}<span class="tag red">{{ s }}</span>{% endfor %}
        </div>
    </div>
</div>

<div class="d-flex gap-1">
    <a href="/roadmap?skills={{ result.missing | join(',') }}" class="btn btn-primary"><i class="fas fa-road"></i> Generate Learning Roadmap</a>
    <a href="/skillgap" class="btn btn-secondary"><i class="fas fa-redo"></i> Re-analyze</a>
</div>
{% endif %}
"""

# ---------- ROADMAP ----------
ROADMAP_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">AI Roadmap Generator</h2>
        <p class="section-subtitle">Personalized weekly preparation plan based on your skill gaps</p>
    </div>
</div>

{% if not roadmap %}
<div class="card fade-in">
    <form method="POST">
        <div class="form-group">
            <label class="form-label">Skills to Learn (comma-separated)</label>
            <textarea name="skills" class="form-control" rows="3" placeholder="docker, kubernetes, aws, terraform...">{{ prefill }}</textarea>
        </div>
        <div class="form-group">
            <label class="form-label">Duration (weeks)</label>
            <select name="weeks" class="form-control">
                <option value="4">4 weeks</option>
                <option value="6">6 weeks</option>
                <option value="8" selected>8 weeks</option>
                <option value="12">12 weeks</option>
            </select>
        </div>
        <button type="submit" class="btn btn-primary"><i class="fas fa-magic"></i> Generate Roadmap</button>
    </form>
</div>

{% else %}
<div class="stat-card fade-in mb-3">
    <div class="d-flex justify-between align-center">
        <div>
            <div class="stat-label">Total Duration</div>
            <div style="font-size:1.3rem;font-weight:800;margin-top:4px;">{{ roadmap|length }} Weeks</div>
        </div>
        <div>
            <div class="stat-label">Total Hours</div>
            <div style="font-size:1.3rem;font-weight:800;margin-top:4px;">{{ total_hours }}h</div>
        </div>
        <a href="/roadmap" class="btn btn-secondary btn-sm"><i class="fas fa-redo"></i> Regenerate</a>
    </div>
</div>

<div class="timeline">
    {% for week in roadmap %}
    <div class="timeline-item fade-in" style="animation-delay:{{ loop.index * 0.08 }}s;">
        <div class="card">
            <div class="card-header">
                <span class="card-title">Week {{ week.week }}: {{ week.focus }}</span>
                <span class="tag blue">{{ week.hours }}h</span>
            </div>
            <ul style="list-style:none;padding:0;">
            {% for task in week.tasks %}
                <li style="padding:6px 0;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:8px;">
                    <i class="fas fa-circle" style="font-size:0.35rem;color:var(--accent-1);"></i>
                    <span class="text-sm">{{ task }}</span>
                </li>
            {% endfor %}
            </ul>
        </div>
    </div>
    {% endfor %}
</div>
{% endif %}
"""

# ---------- LINKEDIN ANALYZER ----------
LINKEDIN_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">LinkedIn Profile Analyzer</h2>
        <p class="section-subtitle">Paste your LinkedIn profile text to get quality analysis and suggestions</p>
    </div>
</div>

{% if not result %}
<div class="card fade-in">
    <form method="POST">
        <div class="form-group">
            <label class="form-label">LinkedIn Profile Text</label>
            <textarea name="profile_text" class="form-control" rows="10" placeholder="Copy and paste your LinkedIn profile text here (headline, about section, experience, skills, etc.)..." required></textarea>
        </div>
        <button type="submit" class="btn btn-primary"><i class="fab fa-linkedin"></i> Analyze Profile</button>
    </form>
</div>

{% else %}
<div class="grid grid-2 mb-3">
    <div class="card fade-in text-center" style="padding:40px;">
        <div class="gauge-container">
            <svg class="gauge-svg" viewBox="0 0 180 180" width="180" height="180">
                <circle class="gauge-bg" cx="90" cy="90" r="75"></circle>
                <circle class="gauge-fill" cx="90" cy="90" r="75"
                    stroke="{{ '#34d399' if result.score >= 70 else '#fbbf24' if result.score >= 40 else '#ef4444' }}"
                    stroke-dasharray="471"
                    stroke-dashoffset="{{ 471 - (471 * result.score / 100) }}">
                </circle>
            </svg>
            <div class="gauge-text">
                <div class="gauge-value" data-count="{{ result.score }}">0</div>
                <div class="gauge-label">Profile Score</div>
            </div>
        </div>
    </div>
    <div class="card fade-in">
        <div class="card-header"><span class="card-title">Score Breakdown</span></div>
        {% for area, score in result.breakdown.items() %}
        <div style="margin-bottom:12px;">
            <div class="d-flex justify-between mb-1">
                <span class="text-sm" style="text-transform:capitalize;font-weight:600;">{{ area }}</span>
                <span class="text-sm text-muted">{{ score }}pts</span>
            </div>
            <div class="progress-bar-track"><div class="progress-bar-fill" style="width:{{ (score / 25 * 100)|int }}%"></div></div>
        </div>
        {% endfor %}
    </div>
</div>

<div class="card fade-in mb-3">
    <div class="card-header"><span class="card-title"><i class="fas fa-lightbulb" style="color:var(--accent-4);margin-right:8px;"></i>Improvement Suggestions</span></div>
    {% for sug in result.suggestions %}
    <div style="display:flex;align-items:flex-start;gap:10px;padding:10px 0;border-bottom:1px solid var(--border);">
        <i class="fas fa-arrow-right" style="color:var(--accent-1);margin-top:3px;font-size:0.8rem;"></i>
        <span class="text-sm">{{ sug }}</span>
    </div>
    {% endfor %}
</div>

<a href="/linkedin" class="btn btn-secondary"><i class="fas fa-redo"></i> Analyze Again</a>
{% endif %}
"""

# ---------- HR SIMULATOR ----------
HR_SIM_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">AI HR Simulator</h2>
        <p class="section-subtitle">Practice behavioral and HR interview questions with evaluation</p>
    </div>
</div>

{% if not question %}
<div class="card fade-in mb-3">
    <div class="card-header"><span class="card-title">HR Interview Practice</span></div>
    <p class="text-secondary mb-3">Get random HR questions with STAR method tips. Practice structuring your behavioral answers.</p>
    <form method="POST">
        <button type="submit" class="btn btn-primary btn-lg"><i class="fas fa-play"></i> Start HR Interview</button>
    </form>
</div>

<div class="card fade-in">
    <div class="card-header"><span class="card-title"><i class="fas fa-star" style="color:var(--accent-4);margin-right:8px;"></i>STAR Method Guide</span></div>
    <div class="grid grid-4">
        <div style="text-align:center;padding:16px;">
            <div style="font-size:1.8rem;font-weight:900;color:var(--accent-1);">S</div>
            <div style="font-weight:600;margin:6px 0;">Situation</div>
            <p class="text-sm text-muted">Describe the context</p>
        </div>
        <div style="text-align:center;padding:16px;">
            <div style="font-size:1.8rem;font-weight:900;color:var(--accent-2);">T</div>
            <div style="font-weight:600;margin:6px 0;">Task</div>
            <p class="text-sm text-muted">Explain your role</p>
        </div>
        <div style="text-align:center;padding:16px;">
            <div style="font-size:1.8rem;font-weight:900;color:var(--accent-3);">A</div>
            <div style="font-weight:600;margin:6px 0;">Action</div>
            <p class="text-sm text-muted">Detail what you did</p>
        </div>
        <div style="text-align:center;padding:16px;">
            <div style="font-size:1.8rem;font-weight:900;color:var(--accent-4);">R</div>
            <div style="font-weight:600;margin:6px 0;">Result</div>
            <p class="text-sm text-muted">Share the outcome</p>
        </div>
    </div>
</div>

{% else %}
<div class="grid grid-2 mb-3">
    <div class="stat-card fade-in">
        <div class="stat-label">Category</div>
        <div style="font-size:1rem;font-weight:700;margin-top:4px;">{{ question.category }}</div>
    </div>
    <div class="stat-card fade-in stagger-1">
        <div class="stat-label">Timer</div>
        <div class="timer-display" id="hr-timer">03:00</div>
    </div>
</div>

<div class="card fade-in mb-3">
    <div class="card-header"><span class="card-title">Question</span></div>
    <p style="font-size:1.15rem;font-weight:600;line-height:1.6;">{{ question.q }}</p>
    <p class="text-muted text-sm mt-2"><i class="fas fa-lightbulb" style="color:var(--accent-4);"></i> {{ question.tips }}</p>
</div>

<div class="card fade-in">
    <form method="POST" action="/hr">
        <input type="hidden" name="q_index" value="{{ q_index }}">
        <input type="hidden" name="evaluate" value="1">
        <div class="form-group">
            <label class="form-label">Your Answer (use the STAR method)</label>
            <textarea name="answer" class="form-control" rows="8" placeholder="Situation: ...\nTask: ...\nAction: ...\nResult: ..." required></textarea>
        </div>
        <div class="d-flex gap-1">
            <button type="submit" class="btn btn-primary"><i class="fas fa-paper-plane"></i> Submit</button>
            <a href="/hr" class="btn btn-secondary">New Question</a>
        </div>
    </form>
</div>

<script>
(function(){var t=180;var el=document.getElementById('hr-timer');
setInterval(function(){t--;if(t<=0)return;
var m=Math.floor(t/60),s=t%60;
el.textContent=String(m).padStart(2,'0')+':'+String(s).padStart(2,'0');
if(t<=30)el.classList.add('danger');else if(t<=60)el.classList.add('warning');
},1000);})();
</script>
{% endif %}

{% if evaluation %}
<div class="card fade-in mt-3" style="border-color:var(--accent-2);">
    <div class="card-header">
        <span class="card-title"><i class="fas fa-check-circle" style="color:var(--accent-2);margin-right:8px;"></i>Evaluation</span>
        <span class="score-big text-accent">{{ evaluation.score }}%</span>
    </div>
    <p>{{ evaluation.feedback }}</p>
    <p class="text-sm text-muted mt-2">Words used: {{ evaluation.word_count }}</p>
</div>
{% endif %}
"""

# ---------- CODING ROUND ----------
CODING_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">Coding Round</h2>
        <p class="section-subtitle">Solve coding challenges with a built-in editor</p>
    </div>
</div>

<div class="grid grid-3 mb-3">
{% for ch in challenges %}
    <div class="card fade-in" style="cursor:pointer;" onclick="loadChallenge({{ ch.id }})">
        <div class="d-flex justify-between align-center">
            <span class="card-title">{{ ch.title }}</span>
            <span class="tag {% if ch.difficulty == 'Easy' %}green{% elif ch.difficulty == 'Medium' %}yellow{% else %}red{% endif %}">{{ ch.difficulty }}</span>
        </div>
        <p class="text-muted text-sm mt-2">{{ ch.description[:60] }}...</p>
    </div>
{% endfor %}
</div>

<div class="card fade-in mb-3" id="challenge-area" style="display:none;">
    <div class="card-header">
        <span class="card-title" id="ch-title"></span>
        <div class="d-flex align-center gap-1">
            <span class="timer-display" id="code-timer" style="font-size:1.2rem;">00:00</span>
        </div>
    </div>
    <p id="ch-desc" style="margin-bottom:16px;line-height:1.7;white-space:pre-wrap;"></p>

    <div class="code-editor-wrapper">
        <textarea class="code-editor" id="code-editor" spellcheck="false"></textarea>
        <div class="code-output" id="code-output" style="display:none;"></div>
    </div>
    <div style="margin-top:16px;display:flex;gap:12px;">
        <button class="btn btn-success" onclick="runCode()"><i class="fas fa-play"></i> Run Code</button>
        <button class="btn btn-primary" onclick="submitCode()"><i class="fas fa-paper-plane"></i> Submit</button>
        <button class="btn btn-secondary" onclick="resetCode()"><i class="fas fa-redo"></i> Reset</button>
    </div>
</div>

<script>
var challenges = {{ challenges | tojson }};
var currentCh = null;
var codeTimerSec = 0;
var codeTimerInterval = null;

function loadChallenge(id) {
    currentCh = challenges.find(function(c){return c.id===id;});
    if(!currentCh) return;
    document.getElementById('ch-title').textContent = currentCh.title;
    document.getElementById('ch-desc').textContent = currentCh.description;
    document.getElementById('code-editor').value = currentCh.template;
    document.getElementById('code-output').style.display='none';
    document.getElementById('challenge-area').style.display='block';
    document.getElementById('challenge-area').scrollIntoView({behavior:'smooth'});
    // Start timer
    codeTimerSec = 0;
    if(codeTimerInterval) clearInterval(codeTimerInterval);
    codeTimerInterval = setInterval(function(){
        codeTimerSec++;
        var m=Math.floor(codeTimerSec/60),s=codeTimerSec%60;
        document.getElementById('code-timer').textContent = String(m).padStart(2,'0')+':'+String(s).padStart(2,'0');
    }, 1000);
}

function runCode() {
    var code = document.getElementById('code-editor').value;
    var outEl = document.getElementById('code-output');
    outEl.style.display = 'block';
    outEl.textContent = 'Running...';
    outEl.className = 'code-output';
    fetch('/api/run-code', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({code:code, challenge_id: currentCh ? currentCh.id : null})
    }).then(function(r){return r.json();}).then(function(data){
        if(data.success) { outEl.textContent = data.output || '(No output)'; outEl.className='code-output'; }
        else { outEl.textContent = 'Error: '+data.error; outEl.className='code-output error'; }
    }).catch(function(e){ outEl.textContent='Request failed: '+e; outEl.className='code-output error'; });
}

function submitCode() {
    runCode();
    if(currentCh && codeTimerInterval) {
        clearInterval(codeTimerInterval);
        // Save score
        fetch('/api/save-score', {
            method:'POST', headers:{'Content-Type':'application/json'},
            body:JSON.stringify({type:'coding', score: 75, details: currentCh.title+' completed in '+codeTimerSec+'s'})
        });
    }
}
function resetCode() {
    if(currentCh) document.getElementById('code-editor').value = currentCh.template;
    document.getElementById('code-output').style.display='none';
}
// Handle Tab key in editor
document.addEventListener('DOMContentLoaded', function(){
    var editor = document.getElementById('code-editor');
    if(editor) editor.addEventListener('keydown', function(e){
        if(e.key==='Tab'){e.preventDefault();var s=this.selectionStart,end=this.selectionEnd;
        this.value=this.value.substring(0,s)+'    '+this.value.substring(end);
        this.selectionStart=this.selectionEnd=s+4;}
    });
});
</script>
"""

# ---------- PERFORMANCE DASHBOARD ----------
PERFORMANCE_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">Performance Dashboard</h2>
        <p class="section-subtitle">Comprehensive analytics of your placement preparation journey</p>
    </div>
</div>

<div class="grid grid-4 mb-3">
    <div class="stat-card fade-in">
        <div class="stat-label">Total Assessments</div>
        <div class="stat-value text-accent" data-count="{{ total }}">0</div>
    </div>
    <div class="stat-card fade-in stagger-1">
        <div class="stat-label">Average Score</div>
        <div class="stat-value" style="color:var(--accent-2)" data-count="{{ avg_score }}">0</div>
    </div>
    <div class="stat-card fade-in stagger-2">
        <div class="stat-label">Best Category</div>
        <div style="font-size:1rem;font-weight:700;margin-top:8px;text-transform:capitalize;">{{ best_cat }}</div>
    </div>
    <div class="stat-card fade-in stagger-3">
        <div class="stat-label">Weakest Category</div>
        <div style="font-size:1rem;font-weight:700;margin-top:8px;text-transform:capitalize;color:var(--danger);">{{ weak_cat }}</div>
    </div>
</div>

<div class="grid grid-2 mb-3">
    <div class="card fade-in">
        <div class="card-header"><span class="card-title">Score Distribution</span></div>
        <div class="chart-container"><canvas id="barChart"></canvas></div>
    </div>
    <div class="card fade-in">
        <div class="card-header"><span class="card-title">Skill Radar</span></div>
        <div class="chart-container"><canvas id="radarChart"></canvas></div>
    </div>
</div>

<div class="card fade-in mb-3">
    <div class="card-header"><span class="card-title">Score History</span></div>
    {% if all_scores %}
    <table class="data-table">
        <thead><tr><th>Type</th><th>Score</th><th>Details</th><th>Date</th></tr></thead>
        <tbody>
        {% for s in all_scores %}
        <tr>
            <td style="text-transform:capitalize;font-weight:600;">{{ s.type }}</td>
            <td>
                <div class="d-flex align-center gap-1">
                    <div class="progress-bar-track" style="width:80px;"><div class="progress-bar-fill" style="width:{{ s.score }}%"></div></div>
                    <span class="text-sm">{{ s.score }}%</span>
                </div>
            </td>
            <td class="text-muted text-sm">{{ s.get('details', '-') }}</td>
            <td class="text-muted text-sm">{{ s.get('created_at', 'N/A') }}</td>
        </tr>
        {% endfor %}
        </tbody>
    </table>
    {% else %}
    <div class="empty-state"><i class="fas fa-chart-bar"></i><p>No scores yet. Complete assessments to see your history.</p></div>
    {% endif %}
</div>

<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>
<script>
document.addEventListener('DOMContentLoaded', function(){
    var catData = {{ cat_scores | tojson }};
    var labels = Object.keys(catData);
    var values = Object.values(catData);

    var isDark = document.documentElement.getAttribute('data-theme') !== 'light';
    var gridColor = isDark ? 'rgba(255,255,255,0.06)' : 'rgba(0,0,0,0.06)';
    var textColor = isDark ? '#94a3b8' : '#64748b';

    // Bar chart
    new Chart(document.getElementById('barChart'), {
        type: 'bar',
        data: {
            labels: labels.map(function(l){return l.charAt(0).toUpperCase()+l.slice(1);}),
            datasets: [{
                label: 'Average Score',
                data: values,
                backgroundColor: ['#818cf8','#34d399','#f472b6','#fbbf24','#38bdf8','#a78bfa'],
                borderRadius: 8, borderSkipped: false,
            }]
        },
        options: {
            responsive: true,
            plugins: { legend: { display: false } },
            scales: {
                y: { beginAtZero: true, max: 100, grid: { color: gridColor }, ticks: { color: textColor } },
                x: { grid: { display: false }, ticks: { color: textColor } }
            }
        }
    });

    // Radar chart
    new Chart(document.getElementById('radarChart'), {
        type: 'radar',
        data: {
            labels: labels.map(function(l){return l.charAt(0).toUpperCase()+l.slice(1);}),
            datasets: [{
                label: 'Skills',
                data: values,
                backgroundColor: 'rgba(129,140,248,0.15)',
                borderColor: '#818cf8',
                borderWidth: 2,
                pointBackgroundColor: '#818cf8',
            }]
        },
        options: {
            responsive: true,
            plugins: { legend: { display: false } },
            scales: {
                r: {
                    beginAtZero: true, max: 100,
                    grid: { color: gridColor },
                    angleLines: { color: gridColor },
                    pointLabels: { color: textColor, font: { size: 11 } },
                    ticks: { display: false }
                }
            }
        }
    });
});
</script>
"""

# ---------- RECOMMENDATIONS ----------
RECOMMEND_CONTENT = """
<div class="section-header">
    <div>
        <h2 class="section-title">Personalized Recommendations</h2>
        <p class="section-subtitle">AI-generated improvement suggestions based on your performance</p>
    </div>
</div>

{% if recs %}
<div class="grid grid-2">
{% for rec in recs %}
    <div class="card fade-in" style="animation-delay:{{ loop.index * 0.06 }}s;">
        <div class="card-header">
            <span class="card-title">{{ rec.title }}</span>
            <span class="badge-{{ rec.priority }}">{{ rec.priority|upper }}</span>
        </div>
        <p class="text-secondary text-sm mb-2">{{ rec.description }}</p>
        <a href="{{ rec.action }}" class="btn btn-primary btn-sm"><i class="fas fa-arrow-right"></i> Take Action</a>
    </div>
{% endfor %}
</div>
{% else %}
<div class="card fade-in">
    <div class="empty-state">
        <i class="fas fa-trophy" style="color:var(--accent-4);opacity:0.6;"></i>
        <p style="margin-top:12px;">Complete some assessments to receive personalized recommendations!</p>
        <div style="margin-top:20px;display:flex;gap:12px;justify-content:center;flex-wrap:wrap;">
            <a href="/resume" class="btn btn-primary btn-sm"><i class="fas fa-file-alt"></i> Analyze Resume</a>
            <a href="/interview" class="btn btn-secondary btn-sm"><i class="fas fa-comments"></i> Mock Interview</a>
            <a href="/coding" class="btn btn-secondary btn-sm"><i class="fas fa-code"></i> Coding Round</a>
        </div>
    </div>
</div>
{% endif %}
"""


# ==========================================================
# SECTION 10: FLASK ROUTES
# ==========================================================

# ---------- INDEX ----------
@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


# ---------- AUTH ----------
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        fullname = request.form.get('fullname', '').strip()
        username = request.form.get('username', '').strip().lower()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not all([fullname, username, email, password]):
            flash('All fields are required.', 'error')
            return redirect(url_for('register'))
        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'error')
            return redirect(url_for('register'))

        existing = users_col.find_one({'username': username})
        if existing:
            flash('Username already exists.', 'error')
            return redirect(url_for('register'))

        users_col.insert_one({
            'fullname': fullname,
            'username': username,
            'email': email,
            'password': generate_password_hash(password),
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
        })
        flash('Account created successfully! Please sign in.', 'success')
        return redirect(url_for('login'))

    return render_auth_page('Register', REGISTER_CONTENT)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip().lower()
        password = request.form.get('password', '')

        user = users_col.find_one({'username': username})
        if user and check_password_hash(user['password'], password):
            session['user_id'] = str(user['_id'])
            session['username'] = user['username']
            session['fullname'] = user.get('fullname', username)
            flash('Welcome back, ' + user.get('fullname', username) + '!', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid username or password.', 'error')
        return redirect(url_for('login'))

    return render_auth_page('Login', LOGIN_CONTENT)


@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out successfully.', 'info')
    return redirect(url_for('login'))


# ---------- DASHBOARD ----------
@app.route('/dashboard')
@login_required
def dashboard():
    uid = session['user_id']
    all_scores = scores_col.find({'user_id': uid})

    score_map = {}
    for s in all_scores:
        t = s.get('type', 'other')
        score_map.setdefault(t, []).append(s.get('score', 0))

    def avg(lst):
        return round(sum(lst) / len(lst)) if lst else 0

    stats = {
        'resume': avg(score_map.get('resume', [])),
        'ats': avg(score_map.get('ats', [])),
        'interview': avg(score_map.get('interview', [])),
        'coding': avg(score_map.get('coding', [])),
    }

    prob = calculate_placement_probability(uid)
    recent = scores_col.find({'user_id': uid})
    # Sort by created_at descending, take last 5
    recent = sorted(recent, key=lambda x: x.get('created_at', ''), reverse=True)[:5]

    return render_page('Dashboard', 'dashboard', DASHBOARD_CONTENT,
                       username=session.get('fullname', session.get('username')),
                       stats=stats,
                       placement_prob=prob['probability'],
                       recent_scores=recent)


# ---------- RESUME ANALYZER ----------
@app.route('/resume', methods=['GET', 'POST'])
@login_required
def resume_analyzer():
    result = None
    skills = {'technical': [], 'soft': []}

    if request.method == 'POST':
        file = request.files.get('resume')
        if file and file.filename:
            filename = secure_filename(file.filename)
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)

            # Extract text
            if filename.lower().endswith('.pdf'):
                text = extract_text_from_pdf(filepath)
            else:
                with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                    text = f.read()

            if not text.strip():
                flash('Could not extract text from the file. Please try a different file.', 'error')
                return redirect(url_for('resume_analyzer'))

            result = analyze_resume_quality(text)
            skills = extract_skills(text)

            # Save to DB
            uid = session['user_id']
            resumes_col.insert_one({
                'user_id': uid,
                'filename': filename,
                'text': text[:5000],
                'skills': skills,
                'score': result['score'],
                'uploaded_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
            })
            scores_col.insert_one({
                'user_id': uid,
                'type': 'resume',
                'score': result['score'],
                'details': f'{len(skills["technical"])} tech + {len(skills["soft"])} soft skills',
                'created_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
            })
        else:
            flash('Please upload a file.', 'error')

    return render_page('Resume Analyzer', 'resume', RESUME_CONTENT,
                       result=result, skills=skills)


# ---------- ATS SCORE ----------
@app.route('/ats', methods=['GET', 'POST'])
@login_required
def ats_score():
    result = None
    if request.method == 'POST':
        file = request.files.get('resume')
        jd = request.form.get('job_description', '')

        if file and file.filename and jd.strip():
            filename = secure_filename(file.filename)
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            file.save(filepath)

            if filename.lower().endswith('.pdf'):
                resume_text = extract_text_from_pdf(filepath)
            else:
                with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
                    resume_text = f.read()

            if resume_text.strip():
                result = calculate_ats_score(resume_text, jd)
                scores_col.insert_one({
                    'user_id': session['user_id'],
                    'type': 'ats',
                    'score': result['score'],
                    'details': f'Keywords: {result["keyword_score"]}%, Skills: {result["skill_score"]}%',
                    'created_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
                })
            else:
                flash('Could not extract text from the resume.', 'error')
        else:
            flash('Please upload a resume and enter a job description.', 'error')

    return render_page('ATS Score', 'ats', ATS_CONTENT, result=result)


# ---------- MOCK INTERVIEW ----------
@app.route('/interview', methods=['GET', 'POST'])
@login_required
def mock_interview():
    question = None
    evaluation = None
    q_index = 0
    q_type = 'technical'
    q_num = 1
    q_total = 1

    if request.method == 'POST':
        q_type = request.form.get('type', 'technical')
        if q_type == 'technical':
            pool = TECHNICAL_QUESTIONS
        elif q_type == 'hr':
            pool = HR_QUESTIONS
        else:
            pool = TECHNICAL_QUESTIONS + HR_QUESTIONS

        q_index = random.randint(0, len(pool) - 1)
        question = pool[q_index]
        q_num = 1
        q_total = 1  # single question mode

    return render_page('Mock Interview', 'interview', INTERVIEW_CONTENT,
                       question=question, evaluation=evaluation,
                       q_index=q_index, q_type=q_type,
                       q_num=q_num, q_total=q_total)


# ---------- EVALUATE ANSWER API ----------
@app.route('/api/evaluate-answer', methods=['POST'])
@login_required
def evaluate_answer_api():
    answer = request.form.get('answer', '')
    q_index = int(request.form.get('q_index', 0))
    q_type = request.form.get('q_type', 'technical')
    is_ajax = request.form.get('ajax', '0') == '1'

    if q_type == 'technical':
        pool = TECHNICAL_QUESTIONS
    elif q_type == 'hr':
        pool = HR_QUESTIONS
    else:
        pool = TECHNICAL_QUESTIONS + HR_QUESTIONS

    if q_index >= len(pool):
        q_index = 0
    question = pool[q_index]

    # HR questions don't have keywords, create basic ones from the question
    if 'keywords' not in question:
        question = dict(question)
        question['keywords'] = [w.lower() for w in question['q'].split() if len(w) > 4][:5]

    evaluation = evaluate_answer(question, answer)

    # Save score
    scores_col.insert_one({
        'user_id': session['user_id'],
        'type': 'interview',
        'score': evaluation['score'],
        'details': question['q'][:50],
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
    })

    if is_ajax:
        return jsonify(evaluation)

    # Re-render interview page with evaluation
    return render_page('Mock Interview', 'interview', INTERVIEW_CONTENT,
                       question=None, evaluation=evaluation,
                       q_index=0, q_type=q_type, q_num=1, q_total=1)


# ---------- VOICE INTERVIEW ----------
@app.route('/voice')
@login_required
def voice_interview():
    question = random.choice(TECHNICAL_QUESTIONS)
    return render_page('Voice Interview', 'voice', VOICE_CONTENT,
                       question=question, questions=TECHNICAL_QUESTIONS)


# ---------- EMOTION DETECTION ----------
@app.route('/emotion')
@login_required
def emotion_detection():
    return render_page('Emotion Detection', 'emotion', EMOTION_CONTENT)


# ---------- PLACEMENT PROBABILITY ----------
@app.route('/placement')
@login_required
def placement_score():
    data = calculate_placement_probability(session['user_id'])
    total_attempts = sum(f['attempts'] for f in data['factors'].values())
    return render_page('Placement Score', 'placement', PLACEMENT_CONTENT,
                       data=data, total_attempts=total_attempts)


# ---------- SKILL GAP ----------
@app.route('/skillgap', methods=['GET', 'POST'])
@login_required
def skill_gap():
    result = None
    if request.method == 'POST':
        user_skills = [s.strip() for s in request.form.get('user_skills', '').split(',') if s.strip()]
        industry = request.form.get('industry', 'Software Development')
        result = generate_skill_gap(user_skills, industry)

        scores_col.insert_one({
            'user_id': session['user_id'],
            'type': 'skills',
            'score': result['coverage'],
            'details': f'{industry}: {len(result["matched"])}/{result["total_required"]} skills',
            'created_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
        })

    return render_page('Skill Gap Analysis', 'skillgap', SKILLGAP_CONTENT,
                       result=result, industries=list(INDUSTRY_SKILLS.keys()))


# ---------- ROADMAP ----------
@app.route('/roadmap', methods=['GET', 'POST'])
@login_required
def roadmap_page():
    roadmap = None
    total_hours = 0
    prefill = request.args.get('skills', '')

    if request.method == 'POST':
        skills_raw = request.form.get('skills', '')
        weeks = int(request.form.get('weeks', 8))
        missing = [s.strip() for s in skills_raw.split(',') if s.strip()]
        roadmap = generate_roadmap(missing, weeks)
        total_hours = sum(w['hours'] for w in roadmap)

    return render_page('AI Roadmap', 'roadmap', ROADMAP_CONTENT,
                       roadmap=roadmap, total_hours=total_hours, prefill=prefill)


# ---------- LINKEDIN ANALYZER ----------
@app.route('/linkedin', methods=['GET', 'POST'])
@login_required
def linkedin_analyzer():
    result = None
    if request.method == 'POST':
        text = request.form.get('profile_text', '')
        if text.strip():
            result = analyze_linkedin_text(text)
            scores_col.insert_one({
                'user_id': session['user_id'],
                'type': 'linkedin',
                'score': result['score'],
                'details': 'LinkedIn profile analysis',
                'created_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
            })
        else:
            flash('Please enter your LinkedIn profile text.', 'error')

    return render_page('LinkedIn Analyzer', 'linkedin', LINKEDIN_CONTENT, result=result)


# ---------- HR SIMULATOR ----------
@app.route('/hr', methods=['GET', 'POST'])
@login_required
def hr_simulator():
    question = None
    evaluation = None
    q_index = 0

    if request.method == 'POST':
        if request.form.get('evaluate'):
            q_index = int(request.form.get('q_index', 0))
            answer = request.form.get('answer', '')
            q = HR_QUESTIONS[q_index % len(HR_QUESTIONS)]
            q_with_kw = dict(q)
            q_with_kw['keywords'] = [w.lower() for w in q['q'].split() if len(w) > 3][:6]
            evaluation = evaluate_answer(q_with_kw, answer)

            scores_col.insert_one({
                'user_id': session['user_id'],
                'type': 'hr',
                'score': evaluation['score'],
                'details': q['q'][:50],
                'created_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
            })
        else:
            q_index = random.randint(0, len(HR_QUESTIONS) - 1)
            question = HR_QUESTIONS[q_index]

    return render_page('HR Simulator', 'hr', HR_SIM_CONTENT,
                       question=question, evaluation=evaluation, q_index=q_index)


# ---------- CODING ROUND ----------
@app.route('/coding')
@login_required
def coding_round():
    return render_page('Coding Round', 'coding', CODING_CONTENT,
                       challenges=CODING_CHALLENGES)


# ---------- RUN CODE API ----------
@app.route('/api/run-code', methods=['POST'])
@login_required
def run_code_api():
    data = request.get_json()
    code = data.get('code', '')
    result = run_user_code(code)
    return jsonify(result)


# ---------- SAVE SCORE API ----------
@app.route('/api/save-score', methods=['POST'])
@login_required
def save_score_api():
    data = request.get_json()
    scores_col.insert_one({
        'user_id': session['user_id'],
        'type': data.get('type', 'other'),
        'score': data.get('score', 0),
        'details': data.get('details', ''),
        'created_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
    })
    return jsonify({'status': 'ok'})


# ---------- PERFORMANCE DASHBOARD ----------
@app.route('/performance')
@login_required
def performance_dashboard():
    uid = session['user_id']
    all_scores = scores_col.find({'user_id': uid})
    all_scores = sorted(all_scores, key=lambda x: x.get('created_at', ''), reverse=True)

    cat_scores = {}
    for s in all_scores:
        t = s.get('type', 'other')
        cat_scores.setdefault(t, []).append(s.get('score', 0))

    cat_avg = {}
    for cat, vals in cat_scores.items():
        cat_avg[cat] = round(sum(vals) / len(vals)) if vals else 0

    total = len(all_scores)
    overall = list(cat_avg.values())
    avg_score = round(sum(overall) / len(overall)) if overall else 0

    best_cat = max(cat_avg, key=cat_avg.get) if cat_avg else 'N/A'
    weak_cat = min(cat_avg, key=cat_avg.get) if cat_avg else 'N/A'

    return render_page('Performance', 'performance', PERFORMANCE_CONTENT,
                       '<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.0/dist/chart.umd.min.js"></script>',
                       total=total, avg_score=avg_score,
                       best_cat=best_cat, weak_cat=weak_cat,
                       all_scores=all_scores[:20],
                       cat_scores=cat_avg)


# ---------- RECOMMENDATIONS ----------
@app.route('/recommend')
@login_required
def recommendations():
    recs = generate_recommendations(session['user_id'])
    return render_page('Recommendations', 'recommend', RECOMMEND_CONTENT, recs=recs)


# ==========================================================
# SECTION 11: MAIN
# ==========================================================
if __name__ == '__main__':
    print("""
    ╔══════════════════════════════════════════╗
    ║        HirePrep AI - Starting...         ║
    ║   Open: http://127.0.0.1:5000            ║
    ╚══════════════════════════════════════════╝
    """)
    app.run(debug=True, host='0.0.0.0', port=5000)

The current project has issues where features like:

* Resume Upload
* Camera Access
* Voice Interview
* Emotion Detection
* ATS Analysis
* MongoDB Storage
* AI Modules

are not working properly.

Rebuild the COMPLETE project properly and ensure ALL features are FULLY FUNCTIONAL and WORKING.

IMPORTANT:

* Every feature must actually work.
* Do NOT give placeholder UI or fake buttons.
* Implement proper backend functionality.
* Fix all broken integrations.
* Ensure camera permission works correctly.
* Ensure resume upload works correctly.
* Ensure MongoDB CRUD operations work correctly.
* Ensure voice input works correctly.
* Ensure ATS scoring works correctly.
* Ensure AI interview modules work correctly.

PROJECT NAME:
HirePrep AI

TECH STACK:

* Flask
* MongoDB
* HTML
* CSS
* JavaScript
* PyPDF2
* NLTK
* spaCy
* Scikit-learn

IMPORTANT REQUIREMENTS:

* Entire project should be inside a SINGLE app.py file.
* Use render_template_string().
* Include all HTML, CSS, and JavaScript inside app.py.
* Make all modules connected properly.
* No broken routes.
* No missing functionality.
* Handle all errors properly.

FEATURES THAT MUST WORK:

1. User Authentication

* Register
* Login
* Logout
* Session management

2. Resume Upload System

* Upload PDF resumes
* Save resumes properly
* Extract text successfully
* Detect skills
* Show extracted data

3. ATS Score Generator

* Generate real ATS score
* Keyword matching
* Missing skills analysis
* Resume suggestions

4. AI Mock Interview

* Generate technical questions
* Generate HR questions
* Personalized questions based on resume skills
* Timer should work

5. Voice Interview Module

* Microphone access should work
* Speech-to-text should work
* Voice answers should be captured correctly

6. Emotion Detection Module

* Webcam access should work
* Real-time face detection
* Emotion detection should work properly

7. Placement Probability Score

* Calculate readiness percentage
* Display charts and analytics

8. Skill Gap Analysis

* Compare skills with industry standards
* Show missing skills

9. AI Roadmap Generator

* Generate learning roadmap dynamically
* Weekly learning recommendations

10. LinkedIn Analyzer

* Analyze LinkedIn profile input
* Generate profile score and suggestions

11. AI HR Simulator

* Simulate HR round
* Behavioral analysis

12. Coding Round Module

* Online code editor
* Coding questions
* Timer
* Score calculation

13. Performance Dashboard

* Analytics
* Interview history
* Charts
* Weak area analysis

14. Recommendation Engine

* Personalized suggestions
* Improvement recommendations

DESIGN REQUIREMENTS:

* Professional UI
* Dark mode + Light mode
* Responsive design
* Modern dashboard
* Clean animations
* Elegant color palette
* Real-world professional look
* Do NOT add any logo automatically

IMPORTANT:

* Ensure camera and microphone permissions are handled correctly.
* Ensure all Flask routes work properly.
* Ensure MongoDB connection is stable.
* Ensure all forms submit correctly.
* Ensure uploaded files save correctly.
* Ensure frontend and backend are connected correctly.
* Ensure all buttons and features are functional.

At the end provide:

1. Full pip install commands
2. MongoDB setup steps
3. How to run the project
4. Required browser permissions
5. Full project execution steps

Generate COMPLETE WORKING CODE only.

