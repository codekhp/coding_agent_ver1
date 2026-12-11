"""CodingAgent 코어 패키지.

GUI(PyQt6)와 분리된 계층 구조:
    agent.llm       LLM API 클라이언트 (OpenAI 호환 스트리밍)
    agent.tools     에이전트 도구 (파일, 셸, 스킬, MCP)
    agent.mcp       MCP 서버 stdio 클라이언트
    agent.skills    SKILL.md 로더
    agent.agent     에이전트 루프(실행기)
    agent.sessions  세션 저장소
"""

__version__ = "0.1.0"
