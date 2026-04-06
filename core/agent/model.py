from langchain_openai import ChatOpenAI
# ChatOpenAI是langchain提供的类，用于构造LLM实例
model = ChatOpenAI(
    model="qwen3.5-plus",
    api_key="sk-sp-0a3405ae81da4052b9643c9f16a23ae6",
    base_url="https://coding.dashscope.aliyuncs.com/v1",
    streaming=True
)