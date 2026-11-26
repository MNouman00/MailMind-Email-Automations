import os
from typing import TypedDict, Optional, List  # <--- ADDED Optional and List HERE
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, END
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

load_dotenv()

# 1. Initialize LLM
llm = ChatGroq(
    model="openai/gpt-oss-120b",
    temperature=0.7,
    api_key=os.getenv("GROQ_API_KEY")
)

# ==========================================
# GRAPH 1: Summarizer
# ==========================================
class AgentState(TypedDict):
    email_body: str
    summary: str

def summarize_email(state: AgentState) -> dict:
    prompt = f"""You are an executive assistant. Summarize the following email in exactly 3 bullet points. 
Focus on: (1) What they want, (2) The deadline, (3) Any required action.

EMAIL:
{state['email_body']}
"""
    response = llm.invoke(prompt)
    return {"summary": response.content}

builder = StateGraph(AgentState)
builder.add_node("summarize", summarize_email)
builder.set_entry_point("summarize")
builder.add_edge("summarize", END)
mail_agent = builder.compile()


# ==========================================
# GRAPH 2: RAG Drafter
# ==========================================
PAST_SENT_EMAILS = [
    {
        "context": "Board deck deadline", 
        "text": "Hi Sarah, I will have the Q3 numbers to you by 5 PM today. I'll drop the updated slides in our shared drive."
    },
    {
        "context": "AWS Billing", 
        "text": "Thanks for the invoice. I've forwarded this to finance and they will process the payment by the due date."
    },
    {
        "context": "Newsletter", 
        "text": "Please unsubscribe me from this list."
    }
]

class DraftState(TypedDict):
    incoming_email: str
    subject: str
    retrieved_style: str
    draft_body: str

def retrieve_style(state: DraftState) -> dict:
    """Simple RAG: Find the most relevant past email based on keywords in the subject."""
    subject_lower = state["subject"].lower()
    best_match = PAST_SENT_EMAILS[0]["text"]
    
    for past in PAST_SENT_EMAILS:
        if any(word in subject_lower for word in past["context"].lower().split()):
            best_match = past["text"]
            break
            
    return {"retrieved_style": best_match}

def generate_draft(state: DraftState) -> dict:
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are an executive assistant drafting an email reply."),
        ("user", """Here is the incoming email:
Subject: {subject}
Body: {incoming_email}

Here is an example of how the user previously replied to a similar situation:
{retrieved_style}

Draft a reply to the incoming email. Match the tone and brevity of the example. Do not invent facts.""")
    ])
    
    chain = prompt | llm | StrOutputParser()
    
    body = chain.invoke({
        "subject": state["subject"],
        "incoming_email": state["incoming_email"],
        "retrieved_style": state["retrieved_style"]
    })
    
    return {"draft_body": body}

draft_builder = StateGraph(DraftState)
draft_builder.add_node("retrieve", retrieve_style)
draft_builder.add_node("draft", generate_draft)

draft_builder.set_entry_point("retrieve")
draft_builder.add_edge("retrieve", "draft")
draft_builder.add_edge("draft", END)

draft_agent = draft_builder.compile()


# ==========================================
# GRAPH 3: Task Extractor
# ==========================================
class ExtractedTask(BaseModel):
    title: str = Field(description="Short, actionable task title")
    due_date: Optional[str] = Field(description="ISO format date string or null if no date mentioned")
    priority: int = Field(description="1 to 5, where 5 is highest priority")
    description: str = Field(description="1-2 sentences of context")

class TaskList(BaseModel):
    tasks: List[ExtractedTask]

class TaskState(TypedDict):
    email_body: str
    extracted_tasks: List[dict]

def extract_tasks_node(state: TaskState) -> dict:
    # Force the LLM to output JSON matching our TaskList schema
    structured_llm = llm.with_structured_output(TaskList)
    
    prompt = f"""Analyze the following email and extract all actionable tasks.
    If there are no tasks, return an empty list.
    
    EMAIL:
    {state['email_body']}
    """
    
    result = structured_llm.invoke(prompt)
    
    # Convert Pydantic models to dicts for the state
    return {"extracted_tasks": [task.model_dump() for task in result.tasks]}

# Build the Task Graph
task_builder = StateGraph(TaskState)
task_builder.add_node("extract_tasks", extract_tasks_node)
task_builder.set_entry_point("extract_tasks")
task_builder.add_edge("extract_tasks", END)

task_agent = task_builder.compile()