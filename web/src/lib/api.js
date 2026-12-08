export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

async function checked(response) {
  if (response.ok) return response
  const body = await response.json().catch(() => null)
  throw new ApiError(body?.error ?? "The gateway could not complete this request.", response.status)
}

export async function admin(path, { method = "GET", body, signal } = {}) {
  const result = await fetch("/api/admin" + path, {
    method,
    signal,
    credentials: "same-origin",
    headers: { "X-Wickport-Console": "1", ...(body && { "Content-Type": "application/json" }) },
    body: body && JSON.stringify(body),
  })
  if (result.status === 401 && path !== "/session") {
    window.dispatchEvent(new Event("wickport:session-expired"))
  }
  const response = await checked(result)
  return response.status === 204 ? undefined : response.json()
}

export async function availableModels(key) {
  const response = await checked(await fetch("/api/tags", {
    headers: { Authorization: "Bearer " + key },
  }))
  return (await response.json()).models
}

export async function streamChat(key, body, onText, signal) {
  const response = await checked(await fetch("/api/chat", {
    method: "POST",
    headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, stream: true }),
    signal,
  }))
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ""
  let final = null
  function readLine(line) {
    if (!line.trim()) return
    const chunk = JSON.parse(line)
    if (chunk.error) throw new Error(chunk.error)
    if (chunk.message?.content) onText(chunk.message.content)
    if (chunk.done === true) final = chunk
  }
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buffer += value
      const lines = buffer.split("\n")
      buffer = lines.pop()
      for (const line of lines) readLine(line)
    }
    readLine(buffer)
    if (!final) throw new Error("The gateway closed the stream before the response finished.")
    return { input_tokens: final.prompt_eval_count, output_tokens: final.eval_count }
  } finally {
    await reader.cancel()
    reader.releaseLock()
  }
}
