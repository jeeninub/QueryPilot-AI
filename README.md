# 🚀 QueryPilot AI

### AI-Powered Natural Language to SQL Analytics using LangChain, Google Gemini & MySQL

QueryPilot AI is an intelligent Natural Language to SQL assistant that enables users to interact with relational databases using plain English. Instead of manually writing SQL queries, users can simply ask business questions, and the application automatically generates, executes, and returns accurate results from a live MySQL database.

Built using **Google Gemini**, **LangChain**, **MySQL**, **ChromaDB**, and **Streamlit**, QueryPilot AI demonstrates how Large Language Models can simplify business analytics and database exploration for both technical and non-technical users.

---

## 📖 Overview

Organizations generate large amounts of structured data, but extracting insights often requires SQL expertise.

QueryPilot AI bridges this gap by allowing users to ask questions naturally, such as:

> **"How many white Adidas T-shirts are left in stock?"**

The application automatically:

- Understands the user's intent
- Retrieves relevant examples using semantic search
- Generates an optimized SQL query
- Executes the query on a MySQL database
- Returns the final result through an intuitive web interface

---

# ✨ Features

- 🤖 Natural Language → SQL conversion using Google Gemini
- 🧠 Few-shot prompting with LangChain
- 🔍 Semantic example retrieval using ChromaDB
- 📚 Hugging Face sentence embeddings
- 🗄️ Live MySQL database integration
- 💻 Interactive Streamlit web interface
- ⚡ Fast and accurate SQL query generation
- 📊 Retail inventory analytics use case

---

# 🏗️ System Architecture

```text
                  User Query
                      │
                      ▼
              Streamlit Interface
                      │
                      ▼
              LangChain Pipeline
                      │
      Semantic Example Retrieval
          (ChromaDB + Embeddings)
                      │
                      ▼
             Google Gemini LLM
                      │
              SQL Query Generation
                      │
                      ▼
                MySQL Database
                      │
                      ▼
              Query Execution
                      │
                      ▼
                Display Results
```

---

# 📸 Example Queries

- How many white Adidas T-shirts are left in stock?
- Show all XS-size Nike T-shirts.
- Calculate the total inventory value.
- Which brand has the highest remaining stock?
- Estimate revenue after applying discounts.

---

# 🛠️ Technology Stack

| Category | Technology |
|----------|------------|
| Language | Python |
| LLM | Google Gemini |
| Framework | LangChain |
| Database | MySQL |
| Vector Database | ChromaDB |
| Embeddings | Hugging Face (all-MiniLM-L6-v2) |
| UI | Streamlit |

---

# 📂 Project Structure

```text
QueryPilot-AI/
│
├── main.py                  # Streamlit application
├── langchain_helper.py      # LangChain workflow
├── few_shots.py             # Few-shot prompt examples
├── requirements.txt         # Project dependencies
├── t_shirt_llm.ipynb        # Development notebook
├── README.md
└── .gitignore
```

---

# ⚙️ Installation

## Clone the repository

```bash
git clone https://github.com/jeeninub/QueryPilot-AI.git
cd QueryPilot-AI
```

---

## Create a Virtual Environment

### Windows

```bash
python -m venv venv
venv\Scripts\activate
```

### Linux / macOS

```bash
python3 -m venv venv
source venv/bin/activate
```

---

## Install Dependencies

```bash
pip install -r requirements.txt
```

---

## Configure Environment Variables

Create an **api.env** file in the project root.

```env
GOOGLE_API_KEY=YOUR_API_KEY
```

---

## Configure MySQL

- Install MySQL Server.
- Create the retail inventory database.
- Import the provided SQL dataset.
- Update database credentials if required.

---

# ▶️ Run the Application

```bash
streamlit run main.py
```

Open your browser and start asking questions in natural language.

---

# 🔄 Workflow

1. User submits a business question.
2. LangChain retrieves relevant few-shot examples.
3. ChromaDB performs semantic similarity search.
4. Google Gemini generates an SQL query.
5. SQL executes on the MySQL database.
6. Results are displayed in the Streamlit interface.

---

# 💼 Applications

- Business Intelligence
- Retail Inventory Management
- Sales Analytics
- AI-Powered Database Querying
- Natural Language Data Exploration
- SQL Automation

---

# 🚀 Future Enhancements

- PostgreSQL support
- SQLite support
- SQL explanation mode
- Interactive charts & dashboards
- Query history
- Multi-database support
- Authentication & role-based access
- Export results to CSV and Excel

---

# 👨‍💻 Author

**Sujal Jain**

B.Tech Computer Science Engineering

The LNM Institute of Information Technology, Jaipur

GitHub: https://github.com/jeeninub

---

## ⭐ Support

If you found this project useful, consider giving it a **Star ⭐** on GitHub.
