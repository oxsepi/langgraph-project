
from langgraph_project.connectors.config import APIConfig
from langgraph_project.connectors.http_client import HTTPAPIClient


def main():
    config = APIConfig(
        name="jsonplaceholder",
        base_url="https://jsonplaceholder.typicode.com",
        timeout=10,
    )

    with HTTPAPIClient(config) as client:
        result = client.request_json(
            endpoint="/posts/1",
            params={"_test": "stage2"},
        )

        assert isinstance(result, dict)
        assert result["id"] == 1

        print("API source:", config.name)
        print("Post ID:", result["id"])
        print("Title:", result["title"])
        print("Stage 2.3 test passed.")


if __name__ == "__main__":
    main()
