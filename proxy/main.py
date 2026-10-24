from fastapi import FastAPI, HTTPException
from heal.transform import transform
import httpx
app = FastAPI()

V2_URL = "http://127.0.0.1:8002/customers/"   
MAPPING = [("id","id"), ("customer_name", "customer.fullName"), ("amount", "totalAmount") ]


@app.get("/users/{user_id}")
def get_customer(user_id: int):

    response =   httpx.get(V2_URL + str(user_id))
    if response.status_code == 200:
        data = response.json()
        newData = transform(data, MAPPING)
        return newData
    elif response.status_code == 404:
        raise HTTPException(status_code=response.status_code, detail="User not found")
    else:
        raise HTTPException(status_code=response.status_code, detail="Unexpected status code")




if __name__ == "__main__":
    import uvicorn
    uvicorn.run("proxy.main:app", host="127.0.0.1", port=8000, reload=True)