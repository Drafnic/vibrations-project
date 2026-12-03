const vertex = `
  attribute vec2 position;
  varying vec2 uv;
  void main() {
    gl_Position = vec4(position, 0.0, 1.0);
    uv = position * 0.5 + 0.5;
  }
`;
const fragment = `
  precision mediump float;
  varying vec2 uv;
  uniform sampler2D source;
  uniform float blackLevel;
  void main() {
    vec3 rgb = texture2D(source, uv).rgb;
    float level = max(max(rgb.r, rgb.g), rgb.b);
    float alpha = smoothstep(blackLevel, blackLevel + 16.0 / 255.0, level);
    gl_FragColor = vec4(rgb, alpha);
  }
`;

function gpuComposite(gl) {
  function compile(type, source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    return shader;
  }

  const program = gl.createProgram();
  gl.attachShader(program, compile(gl.VERTEX_SHADER, vertex));
  gl.attachShader(program, compile(gl.FRAGMENT_SHADER, fragment));
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const blackLevelLocation = gl.getUniformLocation(program, 'blackLevel');

  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const position = gl.getAttribLocation(program, 'position');
  gl.vertexAttribPointer(position, 2, gl.FLOAT, false, 0, 0);
  gl.enableVertexAttribArray(position);

  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, true);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);

  return (video, { x, y, width, height }, blackLevel) => {
    gl.uniform1f(blackLevelLocation, blackLevel / 255);
    gl.viewport(x, gl.canvas.height - y - height, width, height);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, video);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  };
}

export function blackMaskAlpha(level, blackLevel = 12) {
  const t = Math.max(0, Math.min(1, (level - blackLevel) / 16));
  return Math.round(255 * t * t * (3 - 2 * t));
}

function cpuComposite(canvas) {
  const output = canvas.getContext('2d', { alpha: false });
  const scratch = document.createElement('canvas');
  const context = scratch.getContext('2d', { willReadFrequently: true });
  return (video, { x, y, width, height }, blackLevel) => {
    if (scratch.width !== width || scratch.height !== height) {
      scratch.width = width;
      scratch.height = height;
    }
    context.drawImage(video, 0, 0, width, height);
    const frame = context.getImageData(0, 0, width, height);
    const data = frame.data;
    for (let i = 0; i < data.length; i += 4) {
      data[i + 3] = blackMaskAlpha(Math.max(data[i], data[i + 1], data[i + 2]), blackLevel);
    }
    context.putImageData(frame, 0, 0);
    output.drawImage(scratch, x, y);
  };
}

export function createCompositor(canvas) {
  const gl = canvas.getContext('webgl', { alpha: false, preserveDrawingBuffer: true });
  let composite = gl ? gpuComposite(gl) : cpuComposite(canvas);
  if (gl) {
    canvas.addEventListener('webglcontextlost', (event) => event.preventDefault());
    canvas.addEventListener('webglcontextrestored', () => { composite = gpuComposite(gl); });
  }
  const render = (video, blackLevel = 12) => {
    const scale = Math.min(canvas.width / video.videoWidth, canvas.height / video.videoHeight);
    const width = Math.max(1, Math.round(video.videoWidth * scale));
    const height = Math.max(1, Math.round(video.videoHeight * scale));
    composite(video, {
      x: Math.floor((canvas.width - width) / 2),
      y: Math.floor((canvas.height - height) / 2),
      width, height,
    }, blackLevel);
  };
  render.clear = () => {
    if (gl) gl.clear(gl.COLOR_BUFFER_BIT);
    else canvas.getContext('2d').clearRect(0, 0, canvas.width, canvas.height);
  };
  return render;
}