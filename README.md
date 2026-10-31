# LangGraph Project

A modular foundation for building reusable Agentic AI infrastructure with LangGraph.

## Overview

This project aims to provide a reusable infrastructure for Agentic AI applications. It is designed to support integration with multiple external data sources, data processing, and future LangGraph-based agent workflows.

The project is being developed incrementally. The current implementation includes an API connector layer that provides a consistent interface for communicating with HTTP APIs.

## Current Status

### Implemented

- API configuration and validation
- API registry for managing API configurations
- HTTP client for sending requests and receiving JSON responses
- Standardized API results and error handling
- API service layer
- API manager for managing API services
- Automated tests for the connector layer

### In Progress

- Further development of reusable Agentic AI infrastructure
- Extending data processing capabilities
- Improving integration between API services and LangGraph workflows

## Project Structure

```text
langgraph-project/
├── docs/
│   └── connectors/
├── src/
│   └── langgraph_project/
│       ├── connectors/
│       └── graph/
├── .gitignore
├── .python-version
├── pyproject.toml
├── README.md
└── uv.lock
```

The structure may evolve as the project develops.

## Requirements

- Python 3.12
- uv

## Installation

Clone the repository:

```bash
git clone <repository-url>
cd langgraph-project
```

Install the project dependencies:

```bash
uv sync
```

## Running Tests

Run the test suite:

```bash
uv run pytest
```

The connector test suite is designed to validate API configuration, HTTP communication, error handling, service management, and related behavior.

## Documentation

Technical documentation is available in:

```text
docs/connectors/
```

See the documentation in that directory for the connector architecture, design decisions, and testing details.

## Development Principles

The project follows these principles:

- Modular and reusable components
- Separation of API communication from agent logic
- Consistent data and error representations
- Automated testing
- Incremental development

## Project Scope

The API connector layer is an infrastructure component. It is not intended to contain application-specific business logic or domain-specific decision rules.

Future development will build on this foundation.

## License

No license has been specified yet.