const http = require('http');

http.createServer((req, res) => {
  if (req.method !== 'POST' || req.url !== '/api/chat') {
    res.writeHead(501);
    res.end(JSON.stringify({ error: 'Route not modelled' }));
    return;
  }
  const respond = (body) => {
    const content = body.messages?.[0]?.content;
    if (content === 'upstream-error') {
      res.writeHead(500);
      res.end(JSON.stringify({ error: 'Injected failure' }));
      return;
    }
    res.writeHead(200, { 'Content-Type': 'application/x-ndjson' });
    res.write(JSON.stringify({
      model: body.model,
      message: { role: 'assistant', content: 'Hello' },
      done: false,
    }) + '\n');
    if (content === 'incomplete') {
      res.end();
      return;
    }
    res.end(JSON.stringify({
      model: body.model,
      message: { role: 'assistant', content: ' world' },
      done: true,
      prompt_eval_count: 20,
      eval_count: 5,
    }) + '\n');
  };
  if (req.body !== undefined) {
    respond(req.body);
  } else {
    let raw = '';
    req.on('data', chunk => { raw += chunk; });
    req.on('end', () => respond(JSON.parse(raw || '{}')));
  }
}).listen(process.env.PORT);
