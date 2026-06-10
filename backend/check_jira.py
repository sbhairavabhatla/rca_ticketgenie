import os
import requests
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv
import truststore
truststore.inject_into_ssl()

load_dotenv()

auth = HTTPBasicAuth(os.getenv("JIRA_EMAIL"), os.getenv("JIRA_API_TOKEN"))
headers = {'Accept': 'application/json', 'Content-Type': 'application/json'}
url = f'{os.getenv("JIRA_BASE_URL")}/rest/api/3/search/jql'

def count_status(status):
    count = 0
    next_token = None
    while True:
        payload = {'jql': f'project = RT AND status = "{status}"', 'maxResults': 100, 'fields': ['id']}
        if next_token:
            payload['nextPageToken'] = next_token
        r = requests.post(url, json=payload, auth=auth, headers=headers, timeout=15)
        if r.status_code != 200:
            break
        data = r.json()
        count += len(data.get('issues', []))
        if data.get('isLast', True):
            break
        next_token = data.get('nextPageToken')
        if not next_token:
            break
    return count

statuses = ['Backlog', 'To Do', 'Selected for Development', 'In Progress', 'Pending', 'Done']
total_all = 0
for status in statuses:
    c = count_status(status)
    if c > 0:
        print(f'{status}: {c}')
        total_all += c
print(f'Total: {total_all}')
