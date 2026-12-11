/**
 * Copyright(c) Live2D Inc. All rights reserved.
 *
 * Use of this source code is governed by the Live2D Open Software license
 * that can be found at https://www.live2d.com/eula/live2d-open-software-license-agreement_en.html.
 */

export let canvas: HTMLCanvasElement | null = null;
export let gl: WebGLRenderingContext | null = null;
export let s_instance: LAppGlManager | null = null;
/**
 * Cubism SDKのサンプルで使用するWebGLを管理するクラス
 */
export class LAppGlManager {
  /**
   * クラスのインスタンス（シングルトン）を返す。
   * インスタンスが生成されていない場合は内部でインスタンスを生成する。
   *
   * @return クラスのインスタンス
   */
  public static getInstance(): LAppGlManager {
    const currentCanvas = document.getElementById('canvas') as HTMLCanvasElement | null;
    if (
      s_instance == null ||
      !canvas ||
      !gl ||
      canvas !== currentCanvas ||
      !canvas.isConnected ||
      gl.isContextLost()
    ) {
      s_instance = new LAppGlManager();
    }

    return s_instance;
  }

  /**
   * クラスのインスタンス（シングルトン）を解放する。
   */
  public static releaseInstance(): void {
    if (s_instance != null) {
      s_instance.release();
    }

    s_instance = null;
    canvas = null;
    gl = null;
  }

  constructor() {
    // Use existing canvas instead of creating a new one
    canvas = document.getElementById('canvas') as HTMLCanvasElement | null;
    gl = null;

    if (!canvas) {
      console.warn("Canvas element not found during LAppGlManager initialization");
      return;
    }

    gl = (canvas.getContext("webgl2") || canvas.getContext("webgl")) as WebGLRenderingContext | null;

    if (!gl) {
      console.error("Cannot initialize WebGL context on Live2D canvas.");
      gl = null;
    }
  }

  /**
   * 解放する。
   */
  public release(): void {}
}
