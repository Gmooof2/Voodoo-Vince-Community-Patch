// Render one fog-zone draw with real compiled shaders on WARP and write the RGBA result.
//
// harness <vs.dxbc> <ps.dxbc> <vs_cb0.bin> <ps_cb0.bin> <depth.f32> <verts.f32> <width> <height> <out.rgba>
//
// depth.f32: width*height floats, the scene's depth-buffer values (0..1), bound as t2.
// verts.f32: triangle list, 9 floats per vertex (POSITION xyz, COLOR rgba, TEXCOORD uv).
// The target starts as opaque grey; the draw uses SRC_ALPHA / INV_SRC_ALPHA, back-face culling (clockwise
// front faces), no depth test. The game draws each fog pixel once; culling gives the same here.
#define COBJMACROS
#define INITGUID
#include <d3d11.h>
#include <stdio.h>
#include <stdlib.h>

static void *slurp(const char *path, long *size)
{
	FILE *f = fopen(path, "rb");
	if (!f) { fprintf(stderr, "cannot open %s\n", path); exit(2); }
	fseek(f, 0, SEEK_END); *size = ftell(f); fseek(f, 0, SEEK_SET);
	void *p = malloc(*size);
	fread(p, 1, *size, f); fclose(f);
	return p;
}

#define CHECK(x) do { HRESULT hr_ = (x); if (FAILED(hr_)) { fprintf(stderr, "%s failed: 0x%08lx\n", #x, hr_); return 1; } } while (0)

static ID3D11Buffer *cbuffer(ID3D11Device *dev, const void *data, long size)
{
	D3D11_BUFFER_DESC d = { (UINT)((size + 15) & ~15), D3D11_USAGE_DEFAULT, D3D11_BIND_CONSTANT_BUFFER };
	void *padded = calloc(1, d.ByteWidth);
	memcpy(padded, data, size);
	D3D11_SUBRESOURCE_DATA s = { padded };
	ID3D11Buffer *b = NULL;
	if (FAILED(ID3D11Device_CreateBuffer(dev, &d, &s, &b))) { fprintf(stderr, "cbuffer\n"); exit(1); }
	free(padded);
	return b;
}

int main(int argc, char **argv)
{
	if (argc != 10) { fprintf(stderr, "usage: harness vs ps vs_cb ps_cb depth verts w h out\n"); return 2; }
	long vsN, psN, vcbN, pcbN, depthN, vertN;
	void *vs = slurp(argv[1], &vsN), *ps = slurp(argv[2], &psN);
	void *vcb = slurp(argv[3], &vcbN), *pcb = slurp(argv[4], &pcbN);
	float *depth = slurp(argv[5], &depthN), *verts = slurp(argv[6], &vertN);
	UINT w = atoi(argv[7]), h = atoi(argv[8]);

	ID3D11Device *dev; ID3D11DeviceContext *ctx;
	CHECK(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_WARP, NULL, 0, NULL, 0, D3D11_SDK_VERSION, &dev, NULL, &ctx));

	ID3D11VertexShader *v; ID3D11PixelShader *p;
	CHECK(ID3D11Device_CreateVertexShader(dev, vs, vsN, NULL, &v));
	CHECK(ID3D11Device_CreatePixelShader(dev, ps, psN, NULL, &p));
	D3D11_INPUT_ELEMENT_DESC il[] = {
		{ "POSITION", 0, DXGI_FORMAT_R32G32B32_FLOAT, 0, 0, D3D11_INPUT_PER_VERTEX_DATA, 0 },
		{ "COLOR", 0, DXGI_FORMAT_R32G32B32A32_FLOAT, 0, 12, D3D11_INPUT_PER_VERTEX_DATA, 0 },
		{ "TEXCOORD", 0, DXGI_FORMAT_R32G32_FLOAT, 0, 28, D3D11_INPUT_PER_VERTEX_DATA, 0 },
	};
	ID3D11InputLayout *layout;
	CHECK(ID3D11Device_CreateInputLayout(dev, il, 3, vs, vsN, &layout));

	D3D11_BUFFER_DESC vbd = { (UINT)vertN, D3D11_USAGE_DEFAULT, D3D11_BIND_VERTEX_BUFFER };
	D3D11_SUBRESOURCE_DATA vbs = { verts };
	ID3D11Buffer *vb;
	CHECK(ID3D11Device_CreateBuffer(dev, &vbd, &vbs, &vb));
	ID3D11Buffer *vcbB = cbuffer(dev, vcb, vcbN), *pcbB = cbuffer(dev, pcb, pcbN);

	D3D11_TEXTURE2D_DESC dd = { w, h, 1, 1, DXGI_FORMAT_R32_FLOAT, { 1, 0 }, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE };
	D3D11_SUBRESOURCE_DATA ds = { depth, w * 4 };
	ID3D11Texture2D *dtex; ID3D11ShaderResourceView *dsrv;
	CHECK(ID3D11Device_CreateTexture2D(dev, &dd, &ds, &dtex));
	CHECK(ID3D11Device_CreateShaderResourceView(dev, (ID3D11Resource *)dtex, NULL, &dsrv));

	D3D11_TEXTURE2D_DESC rd = { w, h, 1, 1, DXGI_FORMAT_R8G8B8A8_UNORM, { 1, 0 }, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET };
	ID3D11Texture2D *rt; ID3D11RenderTargetView *rtv;
	CHECK(ID3D11Device_CreateTexture2D(dev, &rd, NULL, &rt));
	CHECK(ID3D11Device_CreateRenderTargetView(dev, (ID3D11Resource *)rt, NULL, &rtv));
	float grey[4] = { 0.25f, 0.25f, 0.25f, 1.0f };
	ID3D11DeviceContext_ClearRenderTargetView(ctx, rtv, grey);

	D3D11_SAMPLER_DESC sd = { D3D11_FILTER_MIN_MAG_MIP_POINT, D3D11_TEXTURE_ADDRESS_CLAMP, D3D11_TEXTURE_ADDRESS_CLAMP,
		D3D11_TEXTURE_ADDRESS_CLAMP, 0, 1, D3D11_COMPARISON_NEVER, { 0 }, 0, D3D11_FLOAT32_MAX };
	ID3D11SamplerState *samp;
	CHECK(ID3D11Device_CreateSamplerState(dev, &sd, &samp));
	D3D11_BLEND_DESC bd = { 0 };
	bd.RenderTarget[0] = (D3D11_RENDER_TARGET_BLEND_DESC){ TRUE, D3D11_BLEND_SRC_ALPHA, D3D11_BLEND_INV_SRC_ALPHA,
		D3D11_BLEND_OP_ADD, D3D11_BLEND_ONE, D3D11_BLEND_ZERO, D3D11_BLEND_OP_ADD, D3D11_COLOR_WRITE_ENABLE_ALL };
	ID3D11BlendState *blend;
	CHECK(ID3D11Device_CreateBlendState(dev, &bd, &blend));
	D3D11_RASTERIZER_DESC rsd = { D3D11_FILL_SOLID, D3D11_CULL_BACK, FALSE, 0, 0, 0, TRUE };
	ID3D11RasterizerState *rs;
	CHECK(ID3D11Device_CreateRasterizerState(dev, &rsd, &rs));

	UINT stride = 36, offset = 0;
	ID3D11DeviceContext_IASetInputLayout(ctx, layout);
	ID3D11DeviceContext_IASetVertexBuffers(ctx, 0, 1, &vb, &stride, &offset);
	ID3D11DeviceContext_IASetPrimitiveTopology(ctx, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
	ID3D11DeviceContext_VSSetShader(ctx, v, NULL, 0);
	ID3D11DeviceContext_VSSetConstantBuffers(ctx, 0, 1, &vcbB);
	ID3D11DeviceContext_PSSetShader(ctx, p, NULL, 0);
	ID3D11DeviceContext_PSSetConstantBuffers(ctx, 0, 1, &pcbB);
	ID3D11DeviceContext_PSSetShaderResources(ctx, 2, 1, &dsrv);
	ID3D11DeviceContext_PSSetSamplers(ctx, 0, 1, &samp);
	ID3D11DeviceContext_RSSetState(ctx, rs);
	D3D11_VIEWPORT vp = { 0, 0, (float)w, (float)h, 0, 1 };
	ID3D11DeviceContext_RSSetViewports(ctx, 1, &vp);
	ID3D11DeviceContext_OMSetBlendState(ctx, blend, NULL, 0xffffffff);
	ID3D11DeviceContext_OMSetRenderTargets(ctx, 1, &rtv, NULL);
	ID3D11DeviceContext_Draw(ctx, (UINT)(vertN / 36), 0);

	rd.Usage = D3D11_USAGE_STAGING; rd.BindFlags = 0; rd.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
	ID3D11Texture2D *staging;
	CHECK(ID3D11Device_CreateTexture2D(dev, &rd, NULL, &staging));
	ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource *)staging, (ID3D11Resource *)rt);
	D3D11_MAPPED_SUBRESOURCE m;
	CHECK(ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)staging, 0, D3D11_MAP_READ, 0, &m));
	FILE *out = fopen(argv[9], "wb");
	for (UINT y = 0; y < h; y++) fwrite((char *)m.pData + y * m.RowPitch, 4, w, out);
	fclose(out);
	return 0;
}
