# Public website

Share this link with the teacher:

https://main.d308dqxb724cr5.amplifyapp.com/

The site searches the clustered set of **560,865** papers. Local Docker remains the full Streamlit demo at http://localhost:8501.

## What is running in AWS

Account `205542837194`, region `ap-southeast-2`, Free plan. The EC2 VM `arxivlens` stays **stopped**. Public traffic does not use that VM.

| Piece | Service | Billing shape |
|---|---|---|
| Static pages | Amplify Hosting `arxivlens` | Storage plus page requests |
| Search and Ask | Lambda `arxivlens-public`, container image, 3008 MB, 90 s timeout | Charged while a request is running |
| Public API entry | Lambda Function URL | Same Lambda request |
| Image store | ECR `arxivlens-public` | Image storage |

Idle compute is **$0**. Amplify and ECR still keep a small standing storage cost.

The Function URL is public so the first request after idle can finish. That first request loads the in-memory index and can take about a minute. Later requests on a warm Lambda are much faster.

Frontend API URL:

https://mjnp3kblmzsc3ujp7bc6sgmgli0eiawo.lambda-url.ap-southeast-2.on.aws/

Gemini stays on the Lambda environment. The browser never receives the key.

## Click path for a visitor

1. **About** — API status and 560,865 clustered papers
2. **Search** — `machine unlearning`, category `Machine Learning (cs.LG)`, then open the first paper
3. **Subtopics** — `Computer Vision and Pattern Recognition (cs.CV)` or `Machine Learning (cs.LG)`
4. **Ask** — `What is machine unlearning?`, then open a citation

## Local public stack

The same static pages and in-memory API can run on the Mac:

```bash
PYTHONPATH=src ARXIVLENS_PUBLIC=/Users/MAC/arxivlens-data/public python public_app/serve.py
python -m http.server 8090 --directory public_app/site
```

Open http://127.0.0.1:8090. `public_app/site/config.js` should point at `http://127.0.0.1:8088` for that local check.
