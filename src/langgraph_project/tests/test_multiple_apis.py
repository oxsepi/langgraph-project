
from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.http_client import HTTPAPIClient


def main():
    sources = [
        {
            "name": "jsonplaceholder",
            "base_url": "https://jsonplaceholder.typicode.com",
            "endpoint": "/posts/1",
        },
        {
            "name": "dummyjson",
            "base_url": "https://dummyjson.com",
            "endpoint": "/posts/1",
        },
    ]

    for source in sources:
        config = APIConfig(
            name=source["name"],
            base_url=source["base_url"],
            timeout=10,
        )

        with HTTPAPIClient(config) as client:
            data = client.request_json(source["endpoint"])

        assert isinstance(data, dict)
        assert "id" in data
        assert "title" in data

        print(f"\nAPI source: {source['name']}")
        print("Post ID:", data["id"])
        print("Title:", data["title"])
        print("Fields:", list(data.keys()))

    print("\nStage 2.5 test passed.")


if __name__ == "__main__":
    main()
