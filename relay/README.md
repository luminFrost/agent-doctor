# 의견을 받는 창구

앱의 **의견**에서 보낸 것을 받아 비공개 저장소에 글 하나로 올리는 작은 Cloudflare Worker. GitHub 열쇠를 앱에 넣으면 누구나 꺼낼 수 있어, 열쇠는 여기 비밀값에만 둔다.

- 받은 내용과 보낸 곳의 주소를 저장하거나 기록하지 않는다. 주소는 잇달아 보내는 것을 막는 데만 쓴다.
- 글 5,000자, 사진 3장, 한 곳에서 1분에 5번, 모두 합쳐 하루 100건까지. 바꾸려면 `wrangler.toml`.

## 처음 한 번
1. GitHub → Settings → Developer settings → Fine-grained tokens에서 열쇠를 만든다. 저장소는 의견 저장소 **하나만**, 권한은 **Contents**와 **Issues**만 Read and write.
2. 이 폴더에서:
   ```sh
   npx wrangler@4 login
   npx wrangler@4 deploy
   npx wrangler@4 secret put GITHUB_TOKEN
   ```
3. `deploy`가 알려 준 `https://….workers.dev` 주소를 `app/package.json`의 `feedback.url`에 넣는다.

열쇠의 기한이 지나면 앱에 "지금은 받지 못합니다"가 나온다. 1번을 다시 하고 `secret put`만 다시 돌린다.

시험: `node tests/feedback_test.cjs`
