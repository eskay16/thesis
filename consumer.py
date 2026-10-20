import httpx
import asyncio

BASE_URL = "http://127.0.0.1:8002"   
PATH = "/users/1"  

async def makeRequest():
    async with httpx.AsyncClient(proxy="http://localhost:8000") as client:
        response = await client.get(BASE_URL + PATH)
        response.raise_for_status()
        data = response.json()
        print(data["customer_name"], data["amount"])


asyncio.run(makeRequest())
