"""Interactive chatbot client; leaves the website unchanged.

Start the backend, then run: python -m app.chat_cli --mode sources
"""
import argparse
import json

import httpx


def run(base_url: str, mode: str):
    previous = []
    print('Pháp Điển | /new: đổi chủ đề | /sources: trích nguồn | /lora: mô hình | /exit: thoát')
    print('Phiên chỉ nằm trong RAM của client. Chế độ:', mode)
    with httpx.Client(timeout=httpx.Timeout(210, connect=10)) as client:
        while True:
            try:
                question = input('\nBạn: ').strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if question == '/exit':
                break
            if question == '/new':
                previous.clear()
                print('Đã bắt đầu chủ đề mới.')
                continue
            if question in ('/sources', '/lora'):
                mode = 'sources' if question == '/sources' else 'finetuned'
                print('Chế độ:', mode)
                continue
            if len(question) < 3 or len(question) > 2000:
                print('Câu hỏi cần từ 3 đến 2000 ký tự.')
                continue
            completed = False
            sources = []
            try:
                with client.stream('POST', base_url.rstrip('/') + '/api/v1/chat/stream', json={
                    'question': question, 'mode': mode, 'previous_questions': previous[-3:],
                }) as response:
                    response.raise_for_status()
                    event = ''
                    for line in response.iter_lines():
                        if line.startswith('event:'):
                            event = line[6:].strip()
                        elif line.startswith('data:'):
                            data = json.loads(line[5:].strip())
                            if event == 'token':
                                print(data['text'], end='', flush=True)
                            elif event == 'sources':
                                sources = data['sources']
                            elif event == 'error':
                                print('\n' + data['message'])
                                if sources:
                                    print('Nguồn truy xuất để tự kiểm chứng (chưa phải kết luận):')
                                    for hit in sources:
                                        print(hit['citation'], hit['document']['source_url'])
                                break
                            elif event == 'done':
                                completed = True
                                break
                if completed:
                    previous.append(question)
                    previous = previous[-3:]
                    print()
            except httpx.HTTPError as exc:
                print(f'Không kết nối được chatbot ({type(exc).__name__}). Kiểm tra backend và địa chỉ API.')
            except KeyboardInterrupt:
                print('\nĐã dừng yêu cầu.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8000')
    parser.add_argument('--mode', choices=('finetuned', 'sources'), default='finetuned')
    args = parser.parse_args()
    run(args.url, args.mode)
