/*
 * Origin: extermination-port/src/gs/gpu/em_gs_gpu_pack.c @ 61ae64aa
 * Status: generic
 * Adapt:  Includes ../em_gs_raster.c textually and uses its static functions: it must be kept
 *         in step with the model's internals (Draw, EmGsPending, span_writes_mask, ...).
 * (PS2RecompLibrary copy: not compiled or tested here; include paths assume
 *  -I<runtime>/include -I<runtime>. See runtime/README_GRAPHICS.md.)
 */
/* em_gs_gpu_pack - packs a parsed frame for the GPU GS model's tile kernel
 * (docs/GS_GPU_DESIGN.md section 18).
 *
 * This file compiles the CPU model (../em_gs_raster.c) into itself under
 * its own names (em_gs_gpu_model.h), so everything the kernel is handed
 * per primitive, per row of a triangle and per row / column of a sprite is
 * computed by the model's own functions and expressions: exact by
 * construction. The kernel does the per-pixel work. Build it with the
 * model's flags (-ffp-contract=off). */
#include "em_gs_gpu_model.h"
#include "../em_gs_raster.c"
#include "em_gs_gpu_pack.h"
#include <limits.h>
#include <time.h>

typedef struct { uint64_t m[TC_PAGES / 64]; } Pm;

static void pm_add(Pm *m, PgSpan s)
{
    uint64_t t[TC_PAGES / 64];
    span_writes_mask(&s, 1, 0, t);
    for (uint32_t i = 0; i < TC_PAGES / 64; i++) m->m[i] |= t[i];
}
static int pm_meet(const uint64_t *a, const uint64_t *b)
{
    for (uint32_t i = 0; i < TC_PAGES / 64; i++)
        if (a[i] & b[i]) return 1;
    return 0;
}

#define GROW(k, arr, n, cap, need) \
    do { \
        if ((need) > (k)->cap) { \
            uint32_t c_ = (k)->cap ? (k)->cap : 4096u; \
            while (c_ < (need)) c_ *= 2u; \
            void *p_ = realloc((k)->arr, (size_t)c_ * sizeof *(k)->arr); \
            if (!p_) { (k)->failed = 1; return -1; } \
            (k)->arr = p_; (k)->cap = c_; \
        } \
    } while (0)

static void fill_pool_free(EmGsGpuPack *k);

void em_gs_gpu_pack_free(EmGsGpuPack *k)
{
    free(k->src); free(k->prims); free(k->states); free(k->rows); free(k->tab); free(k->clut); free(k->tile_off);
    free(k->tile_list); free(k->steps); free(k->stq);
    fill_pool_free(k);
    memset(k, 0, sizeof *k);
}

/* The kernel takes this primitive's state. */
static int why_not(const struct EmGsPending *p)
{
    const Draw *d = &p->d;
    if (p->kind != 3 && p->kind != 6) return EM_GS_GPU_WHY_KIND;
    if (d->fpsm != EM_GS_PSMCT32 && d->fpsm != EM_GS_PSMCT24) return EM_GS_GPU_WHY_FRAME;
    /* (ZTE with ZTST ALWAYS and ZMSK 1 neither reads nor writes Z: plot_dst) */
    if (d->zte && (d->ztst >= 2 || !d->zmsk) && d->zpsm != EM_GS_PSMZ32 && d->zpsm != EM_GS_PSMZ24)
        return EM_GS_GPU_WHY_Z;
    if (d->tme) {
        switch (d->tpsm) {
        case EM_GS_PSMCT32: case EM_GS_PSMCT24: case EM_GS_PSMCT16: case EM_GS_PSMCT16S: case EM_GS_PSMT8:
        case EM_GS_PSMT4: case EM_GS_PSMT8H: case EM_GS_PSMT4HL: case EM_GS_PSMT4HH: break;
        default: return EM_GS_GPU_WHY_TEX;
        }
    }
    return -1;
}

static void state_of(const Draw *d, uint32_t clut, GState *s)
{
    memset(s, 0, sizeof *s);
    s->flags = (d->tme ? GF_TME : 0) | (d->fst ? GF_FST : 0) | (((d->prim >> 3) & 1) ? GF_IIP : 0)
             | (d->fog ? GF_FOG : 0) | (d->abe ? GF_ABE : 0) | (d->pabe ? GF_PABE : 0) | (d->fba ? GF_FBA : 0)
             | (d->colclamp ? GF_COLCLAMP : 0) | (d->date ? GF_DATE : 0) | (d->datm ? GF_DATM : 0)
             | (d->zte ? GF_ZTE : 0) | (d->zmsk ? GF_ZMSK : 0) | (d->mmag ? GF_BIL : 0) | (d->tcc ? GF_TCC : 0)
             | (d->aem ? GF_AEM : 0) | (d->ate ? GF_ATE : 0) | (d->fpsm == EM_GS_PSMCT24 ? GF_F24 : 0)
             | (d->zpsm == EM_GS_PSMZ24 ? GF_Z24 : 0);
    s->tests = (uint32_t)d->ztst | (uint32_t)d->atst << 2 | (uint32_t)d->afail << 5 | d->tfx << 7
             | (uint32_t)d->scanmsk << 9 | (uint32_t)d->ba << 11 | (uint32_t)d->bb << 13 | (uint32_t)d->bc << 15
             | (uint32_t)d->bd << 17 | (uint32_t)d->wms << 19 | (uint32_t)d->wmt << 21;
    s->aref = (uint32_t)d->aref; s->fix = (uint32_t)d->fix;
    s->fbp = d->fbp; s->fbw = d->fbw; s->zbp = d->zbp; s->fbmsk = d->fbmsk;
    s->fogcol = (uint32_t)d->fogcol[0] | (uint32_t)d->fogcol[1] << 8 | (uint32_t)d->fogcol[2] << 16;
    if (d->tme) {
        s->tbp = d->tbp; s->tbw = d->tbw; s->tpsm = d->tpsm; s->tw = d->tw; s->th = d->th; s->cpsm = d->cpsm;
        s->csa = d->csa; s->minu = d->minu; s->maxu = d->maxu; s->minv = d->minv; s->maxv = d->maxv;
        s->ta0 = d->ta0; s->ta1 = d->ta1; s->clut = clut;
    }
}

/* A sprite (draw_sprite): its rectangle, and the texel coordinate of every
 * column and row by the model's expressions. 1: packed; 0: draws nothing. */
static int pack_sprite(EmGsGpuPack *k, const Draw *d, const EmGsVertex *v0, const EmGsVertex *v1, GPrim *g)
{
    int X0 = wx(d->c, v0->x), Y0 = wy(d->c, v0->y), X1 = wx(d->c, v1->x), Y1 = wy(d->c, v1->y);
    int xa = X0 < X1 ? X0 : X1, xb = X0 < X1 ? X1 : X0, ya = Y0 < Y1 ? Y0 : Y1, yb = Y0 < Y1 ? Y1 : Y0;
    int px0 = (int)floordiv64(xa + 15, 16), px1 = (int)floordiv64(xb + 15, 16) - 1;
    int py0 = (int)floordiv64(ya + 15, 16), py1 = (int)floordiv64(yb + 15, 16) - 1;
    if (px0 < d->sx0) px0 = d->sx0;
    if (px1 > d->sx1) px1 = d->sx1;
    if (py0 < d->sy0) py0 = d->sy0;
    if (py1 > d->sy1) py1 = d->sy1;
    if (px0 > px1 || py0 > py1) return 0;
    g->kind = 0;
    g->x0 = px0; g->x1 = px1; g->y0 = py0; g->y1 = py1;
    g->rgba = (uint32_t)v1->rgba[0] | (uint32_t)v1->rgba[1] << 8 | (uint32_t)v1->rgba[2] << 16
            | (uint32_t)v1->rgba[3] << 24;
    g->f = v1->f;
    g->z = v1->z;
    if (!d->tme) return 1;
    double s0 = 0, s1 = 0, t0 = 0, t1 = 0, qq = 1;
    if (!d->fst) {
        qq = f32_of(v1->q);
        s0 = f32_of(v0->s); s1 = f32_of(v1->s); t0 = f32_of(v0->t); t1 = f32_of(v1->t);
        if (d->stq_grid && qq > 0.0 && isfinite(qq)) {
            int E = q_exponent(qq);
            s0 = stq_trunc_st(s0, E); s1 = stq_trunc_st(s1, E);
            t0 = stq_trunc_st(t0, E); t1 = stq_trunc_st(t1, E);
            qq = stq_trunc_q(qq, E);
        }
    }
    /* STQ: the corners in texels for the UV rules (the model's draw_sprite) */
    float su0 = 0, su1 = 0, sv0 = 0, sv1 = 0;
    const int stq_cols = !d->fst && stq_texels(s0, qq, d->tw, &su0) && stq_texels(s1, qq, d->tw, &su1);
    const int stq_rows = !d->fst && stq_texels(t0, qq, d->th, &sv0) && stq_texels(t1, qq, d->th, &sv1);
    float vrow = 0.0f, vstep = 0.0f;
    const int vacc = (d->fst || stq_rows) && Y1 != Y0;
    if (vacc)
        vrow = d->fst ? uv_row_start(uv_texels(v0->v), uv_texels(v1->v), Y0, Y1, py0, d->mmag, &vstep)
                      : uv_row_start(sv0, sv1, Y0, Y1, py0, d->mmag, &vstep);
    UvCols ucols;
    if (d->fst)
        uv_cols_init(&ucols, uv_texels(v0->u), uv_texels(v1->u), X0, X1, px0, d->mmag);
    else
        uv_cols_init(&ucols, su0, su1, X0, X1, px0, d->mmag);
    const uint32_t nu = (uint32_t)(px1 - px0 + 1), nv = (uint32_t)(py1 - py0 + 1);
    GROW(k, tab, ntab, ctab, k->ntab + nu + nv);
    g->tab_u = k->ntab; g->tab_v = k->ntab + nu;
    int64_t *tu = k->tab + g->tab_u, *tv = k->tab + g->tab_v;
    k->ntab += nu + nv;
    for (int x = px0; x <= px1; x++) {
        int64_t U16;
        if (d->fst) {
            U16 = (X1 == X0) ? (int64_t)v0->u : uv_cols_u16(&ucols, x);
        } else if (stq_cols && X1 != X0) {
            U16 = uv_cols_u16(&ucols, x);
        } else {
            double t = (X1 == X0) ? 0.0 : (double)(16 * x - X0) / (double)(X1 - X0);
            U16 = stq_div(s0 + (s1 - s0) * t, qq, (int)d->tw);
        }
        tu[x - px0] = U16;
    }
    for (int y = py0; y <= py1; y++, vrow += vstep) {
        int64_t V16;
        if (d->fst) {
            V16 = vacc ? uv_row_v16(vrow, d->mmag) : (int64_t)v0->v;
        } else if (vacc) {
            V16 = uv_row_v16(vrow, d->mmag);
        } else {
            double t = (Y1 == Y0) ? 0.0 : (double)(16 * y - Y0) / (double)(Y1 - Y0);
            V16 = stq_div(t0 + (t1 - t0) * t, qq, (int)d->th);
        }
        tv[y - py0] = V16;
    }
    return 1;
}

/* The pages the texels a packed sprite samples lie in (its columns' and
 * rows' wrapped indices, as sample() takes them), added to T. */
static void sprite_texels(const EmGsGpuPack *k, const Draw *d, const GPrim *g, Pm *T)
{
    int lo[2] = {INT_MAX, INT_MAX}, hi[2] = {INT_MIN, INT_MIN};
    for (int ax = 0; ax < 2; ax++) {
        const int64_t *t = k->tab + (ax ? g->tab_v : g->tab_u);
        const int n = ax ? g->y1 - g->y0 + 1 : g->x1 - g->x0 + 1;
        for (int i = 0; i < n; i++) {
            const int64_t c = d->mmag ? t[i] - 8 : t[i];
            for (int j = 0; j <= (d->mmag ? 1 : 0); j++) {
                const int q = (int)(c >> 4) + j, w = ax ? wrap_v(d, q) : wrap_u(d, q);
                if (w < lo[ax]) lo[ax] = w;
                if (w > hi[ax]) hi[ax] = w;
            }
        }
    }
    PgSpan s;
    if (pg_span(d->tpsm, d->tbp, d->tbw, lo[0], hi[0], lo[1], hi[1], &s)) pm_add(T, s);
}

/* A textured triangle's rule and its setup, as draw_triangle picks them:
 * GT_AFFINE (pa: the U and V attributes in texels; the Q-equal STQ
 * triangles in stq_texels' range, and every UV triangle), or GT_STEP (pl:
 * S, T, Q; *B the block, 4 or 8). */
static uint32_t tri_tex(const Draw *d, const EmGsVertex *V[3], const int X[3], const int Y[3], StqSetup *su,
                        StqAttr pl[3], StqAttr pa[2], int *B)
{
    *B = 4;
    if (!d->tme) return GT_NONE;
    if (d->fst) {
        uv_affine(su, pa, V, X, Y);
        return GT_AFFINE;
    }
    double sv[3], tv[3], qv[3];
    for (int i = 0; i < 3; i++) {
        sv[i] = f32_of(V[i]->s); tv[i] = f32_of(V[i]->t); qv[i] = f32_of(V[i]->q);
        if (d->stq_grid && qv[i] > 0.0 && isfinite(qv[i])) {
            int E = q_exponent(qv[i]);
            sv[i] = stq_trunc_st(sv[i], E); tv[i] = stq_trunc_st(tv[i], E); qv[i] = stq_trunc_q(qv[i], E);
        }
    }
    *B = stq_planes(su, pl, sv, tv, qv, X, Y);
    return stq_affine(su, pa, sv, tv, qv, d->tw, d->th) ? GT_AFFINE : GT_STEP;
}

/* A triangle (draw_triangle), first half: its rows' spans (tri_span, the
 * scissor) and the room its rows take in the row and stq buffers. What a
 * row holds besides is pack_fill's. 1: packed; 0: draws nothing. */
static int pack_triangle(EmGsGpuPack *k, const Draw *d, const EmGsVertex *v0, const EmGsVertex *v1,
                         const EmGsVertex *v2, GPrim *g)
{
    int X[3] = {wx(d->c, v0->x), wx(d->c, v1->x), wx(d->c, v2->x)};
    int Y[3] = {wy(d->c, v0->y), wy(d->c, v1->y), wy(d->c, v2->y)};
    int64_t A = (int64_t)(X[1] - X[0]) * (Y[2] - Y[0]) - (int64_t)(Y[1] - Y[0]) * (X[2] - X[0]);
    if (A == 0)
        return 0;
    const EmGsVertex *V[3] = {v0, v1, v2};
    /* the binary32 edges (tri_edges) */
    TriEdges te;
    tri_edges(&te, X, Y);
    int ymin = Y[0], ymax = Y[0];
    for (int i = 1; i < 3; i++) {
        if (Y[i] < ymin) ymin = Y[i];
        if (Y[i] > ymax) ymax = Y[i];
    }
    int py0 = (int)floordiv64(ymin + 15, 16), py1 = (int)floordiv64(ymax, 16);
    if (py0 < d->sy0) py0 = d->sy0;
    if (py1 > d->sy1) py1 = d->sy1;
    if (py0 > py1)
        return 0;
    StqSetup su;
    StqAttr pl[3], pa[2];
    int B;
    g->kind = 1;
    g->tmode = tri_tex(d, V, X, Y, &su, pl, pa, &B);
    g->tshift = B == 8 ? 3 : 2;
    const uint32_t nr = (uint32_t)(py1 - py0 + 1);
    GROW(k, rows, nrows, crows, k->nrows + nr);
    GRow *rows = k->rows + k->nrows;
    int xmin = INT_MAX, xmax = INT_MIN, yfirst = INT_MAX, ylast = INT_MIN;
    uint32_t nstq = k->nstq;
    for (int y = py0; y <= py1; y++) {
        GRow *rw = &rows[y - py0];
        memset(rw, 0, sizeof *rw);
        rw->lo = 1; rw->hi = 0;
        int64_t lo, hi;
        if (!tri_span(&te, y, &lo, &hi))
            continue;
        if (lo < d->sx0) lo = d->sx0;
        if (hi > d->sx1) hi = d->sx1;
        if (lo > hi)
            continue;
        rw->lo = (int)lo; rw->hi = (int)hi;
        rw->zw = nstq;
        nstq += (uint32_t)(hi - lo + 1);
        if (g->tmode == GT_STEP) {
            /* the row's blocks, from the one that holds its first pixel */
            rw->stq = nstq;
            nstq += (uint32_t)((((int)hi - ((int)lo & ~(B - 1))) >> g->tshift) + 1) * 3u * (uint32_t)B;
        }
        if ((int)lo < xmin) xmin = (int)lo;
        if ((int)hi > xmax) xmax = (int)hi;
        if (y < yfirst) yfirst = y;
        ylast = y;
    }
    if (xmin > xmax)
        return 0;
    GROW(k, stq, nstq, cstq, nstq);
    k->nstq = nstq;
    /* the rows from the first drawn one to the last */
    g->tab_u = k->nrows + (uint32_t)(yfirst - py0);
    k->nrows += (uint32_t)(ylast - py0 + 1);
    g->x0 = xmin; g->x1 = xmax; g->y0 = yfirst; g->y1 = ylast;
    return 1;
}

/* A triangle, second half: its setup and every drawn row's starts, by the
 * model's expressions (draw_triangle), and for GT_STEP the row's S, T, Q
 * block by block, stepped by the model's own stq_row_init / stq_row_at.
 * It writes the packed primitive g and its own rows and stq words only, so
 * triangles are filled side by side. */
static void fill_triangle(EmGsGpuPack *k, const struct EmGsPending *p, GPrim *g)
{
    struct EmGsPending q = *p;
    q.d.c = &q.c;
    const Draw *d = &q.d;
    const EmGsVertex *v0 = &q.v[0], *v1 = &q.v[1], *v2 = &q.v[2];
    int X[3] = {wx(d->c, v0->x), wx(d->c, v1->x), wx(d->c, v2->x)};
    int Y[3] = {wy(d->c, v0->y), wy(d->c, v1->y), wy(d->c, v2->y)};
    int64_t A = (int64_t)(X[1] - X[0]) * (Y[2] - Y[0]) - (int64_t)(Y[1] - Y[0]) * (X[2] - X[0]);
    const EmGsVertex *V[3] = {v0, v1, v2};
    int iip = (int)((d->prim >> 3) & 1);
    Plane pc[4], pf;
    for (int c = 0; c < 4; c++)
        pc[c] = plane(V[0]->rgba[c], V[1]->rgba[c], V[2]->rgba[c], X[0], Y[0], X[1], Y[1], X[2], Y[2]);
    pf = plane(V[0]->f, V[1]->f, V[2]->f, X[0], Y[0], X[1], Y[1], X[2], Y[2]);
    ColSetup csu;
    if (iip || d->fog)
        col_setup(&csu, V, X, Y);
    /* Z (z_setup): the setup's binary32 factors, the block step and the
     * binary32 lane offsets per triangle, the row start per row */
    StqSetup zsetup;
    stq_setup(&zsetup, X, Y);
    ZSetup zsu;
    z_setup(&zsu, &zsetup, V);
    g->rgba = (uint32_t)v2->rgba[0] | (uint32_t)v2->rgba[1] << 8 | (uint32_t)v2->rgba[2] << 16
            | (uint32_t)v2->rgba[3] << 24;
    for (int c = 0; c < 4; c++) {
        g->cstep[c] = iip ? (i32)step512(&pc[c], A) : 0;
        for (int dd = 1; dd <= 3; dd++)
            g->cl[c * 3 + dd - 1] = iip ? (i32)lane128(&pc[c], A, dd) : 0;
    }
    g->fstep = d->fog ? (i32)step512(&pf, A) : 0;
    for (int dd = 1; dd <= 3; dd++)
        g->fl[dd - 1] = d->fog ? (i32)lane128(&pf, A, dd) : 0;
    StqSetup su;
    StqAttr pl[3], pa[2];
    int B;
    const uint32_t tmode = tri_tex(d, V, X, Y, &su, pl, pa, &B);
    StqRow sr;
    sr.aff = 0;
    GRow *rows = k->rows + g->tab_u;
    int first = 1;
    for (int y = g->y0; y <= g->y1; y++) {
        GRow *rw = &rows[y - g->y0];
        if (rw->lo > rw->hi)
            continue;
        const int xd = rw->lo;
        if (iip)
            for (int c = 0; c < 4; c++)
                rw->cacc[c] = (i32)col_start128(&csu, c, xd, y);
        if (d->fog)
            rw->facc = (i32)col_start128(&csu, 4, xd, y);
        /* Z along the row (z_row, z_pix), as draw_triangle steps it */
        {
            const int xr = xd & ~3;
            ZRow zr;
            z_row(&zr, &zsu, z_start(&zsu, &zsetup, xd, y), xd - xr);
            uint32_t *zo = k->stq + rw->zw;
            for (int x = xd; x <= rw->hi; x++) {
                const uint64_t z = z_pix(&zr, &zsu, (x - xr) >> 2, (x - xr) & 3);
                *zo++ = z > 0xFFFFFFFFu ? 0xFFFFFFFFu : (uint32_t)z;
            }
        }
        if (tmode == GT_AFFINE) {
            stq_row_init_aff(&sr, &su, pa, xd, y, d->mmag);
            rw->aw[0] = sr.aw0[0]; rw->aw[1] = sr.aw0[1];
            if (first) {
                /* (the group steps and the lane offsets are the triangle's) */
                first = 0;
                for (int a = 0; a < 2; a++) {
                    g->ag4[a] = sr.ag4[a];
                    for (int j = 0; j < 7; j++) g->alane[a * 7 + j] = sr.alane[a][j];
                }
            }
        } else if (tmode == GT_STEP) {
            stq_row_init(&sr, B, &su, pl, xd, y);
            uint32_t *o = k->stq + rw->stq;
            for (int xb = sr.xr; xb <= rw->hi; xb += B) {
                double S, T, Q;
                stq_row_at(&sr, xb, &S, &T, &Q);         /* (steps the lanes to xb's block) */
                for (int a = 0; a < 3; a++, o += B)
                    memcpy(o, sr.cur[a], (size_t)B * 4u);
            }
        }
    }
}

/* The fill's threads: each takes runs of FILL_RUN packed primitives until
 * none is left. A pool of pthreads kept in the pack (k->pool); the caller's
 * thread fills beside them. */
#define FILL_RUN 32u
#if !defined(_WIN32)
#include <pthread.h>
#include <stdatomic.h>
#define FILL_MAX 8u
typedef struct {
    pthread_mutex_t lock;
    pthread_cond_t go, done;
    pthread_t thread[FILL_MAX];
    uint32_t n, running;
    uint64_t generation;
    int quit;
    EmGsGpuPack *k;
    const EmGsList *l;
    atomic_uint next;
} FillPool;
#endif

static void fill_run(EmGsGpuPack *k, const EmGsList *l, uint32_t a, uint32_t b)
{
    for (uint32_t i = a; i < b; i++)
        if (k->prims[i].kind == 1u) fill_triangle(k, ls_prim(l, k->src[i]), &k->prims[i]);
}

#if !defined(_WIN32)
static void fill_take(FillPool *fp)
{
    EmGsGpuPack *k = fp->k;
    for (;;) {
        const uint32_t a = atomic_fetch_add(&fp->next, FILL_RUN);
        if (a >= k->nprims) return;
        fill_run(k, fp->l, a, a + FILL_RUN < k->nprims ? a + FILL_RUN : k->nprims);
    }
}

static void *fill_main(void *arg)
{
    FillPool *fp = arg;
    uint64_t seen = 0;
    for (;;) {
        pthread_mutex_lock(&fp->lock);
        while (!fp->quit && fp->generation == seen) pthread_cond_wait(&fp->go, &fp->lock);
        if (fp->quit) { pthread_mutex_unlock(&fp->lock); return NULL; }
        seen = fp->generation;
        pthread_mutex_unlock(&fp->lock);
        fill_take(fp);
        pthread_mutex_lock(&fp->lock);
        if (--fp->running == 0) pthread_cond_signal(&fp->done);
        pthread_mutex_unlock(&fp->lock);
    }
}

static FillPool *fill_pool(EmGsGpuPack *k)
{
    if (k->pool) return k->pool;
    FillPool *fp = calloc(1, sizeof *fp);
    if (!fp) return NULL;
    pthread_mutex_init(&fp->lock, NULL);
    pthread_cond_init(&fp->go, NULL);
    pthread_cond_init(&fp->done, NULL);
    const uint32_t want = (k->threads > FILL_MAX + 1u ? FILL_MAX + 1u : k->threads) - 1u;
    pthread_attr_t attr;
    const int attr_ok = pthread_attr_init(&attr) == 0;
#if defined(__APPLE__)
    /* (the frame's critical path, as em_gs_world's workers: scheduling only) */
    if (attr_ok) (void)pthread_attr_set_qos_class_np(&attr, QOS_CLASS_USER_INTERACTIVE, 0);
#endif
    for (; fp->n < want; fp->n++)
        if (pthread_create(&fp->thread[fp->n], attr_ok ? &attr : NULL, fill_main, fp) != 0) break;
    if (attr_ok) pthread_attr_destroy(&attr);
    k->pool = fp;
    return fp;
}

static void fill_pool_free(EmGsGpuPack *k)
{
    FillPool *fp = k->pool;
    if (!fp) return;
    pthread_mutex_lock(&fp->lock);
    fp->quit = 1;
    pthread_cond_broadcast(&fp->go);
    pthread_mutex_unlock(&fp->lock);
    for (uint32_t i = 0; i < fp->n; i++) pthread_join(fp->thread[i], NULL);
    pthread_mutex_destroy(&fp->lock);
    pthread_cond_destroy(&fp->go);
    pthread_cond_destroy(&fp->done);
    free(fp);
    k->pool = NULL;
}
#else
static void fill_pool_free(EmGsGpuPack *k) { (void)k; }
#endif

/* Fills every packed triangle (fill_triangle). */
static void pack_fill(EmGsGpuPack *k, const EmGsList *l)
{
#if !defined(_WIN32)
    FillPool *fp = k->threads > 1u && k->nprims > 2u * FILL_RUN ? fill_pool(k) : NULL;
    if (fp && fp->n) {
        fp->k = k; fp->l = l;
        atomic_store(&fp->next, 0u);
        pthread_mutex_lock(&fp->lock);
        fp->running = fp->n;
        fp->generation++;
        pthread_cond_broadcast(&fp->go);
        pthread_mutex_unlock(&fp->lock);
        fill_take(fp);
        pthread_mutex_lock(&fp->lock);
        while (fp->running) pthread_cond_wait(&fp->done, &fp->lock);
        pthread_mutex_unlock(&fp->lock);
        return;
    }
#endif
    fill_run(k, l, 0, k->nprims);
}

/* The tile columns tx0..tx1 primitive g reaches in tile row ty. */
static int band_range(const EmGsGpuPack *k, const GPrim *g, int ty, int *tx0, int *tx1)
{
    if (g->kind == 0) {
        *tx0 = g->x0 >> GS_TILE_SHIFT; *tx1 = g->x1 >> GS_TILE_SHIFT;
        return 1;
    }
    const int ya = g->y0 > ty * GS_TILE ? g->y0 : ty * GS_TILE, yb = g->y1 < ty * GS_TILE + GS_TILE - 1 ? g->y1 : ty * GS_TILE + GS_TILE - 1;
    int lo = INT_MAX, hi = INT_MIN;
    for (int y = ya; y <= yb; y++) {
        const GRow *rw = &k->rows[g->tab_u + (uint32_t)(y - g->y0)];
        if (rw->lo > rw->hi) continue;
        if (rw->lo < lo) lo = rw->lo;
        if (rw->hi > hi) hi = rw->hi;
    }
    if (lo > hi) return 0;
    *tx0 = lo >> GS_TILE_SHIFT; *tx1 = hi >> GS_TILE_SHIFT;
    return 1;
}

/* Ends the dispatch of primitives p0 .. nprims - 1 (spans s0 .. s1 - 1):
 * its grid and every tile's primitives, in list order. */
static int close_dispatch(EmGsGpuPack *k, uint32_t p0, uint32_t p1, uint32_t s0, uint32_t s1)
{
    if (p0 == p1) return 0;
    int x0 = INT_MAX, x1 = INT_MIN, y0 = INT_MAX, y1 = INT_MIN;
    for (uint32_t i = p0; i < p1; i++) {
        const GPrim *g = &k->prims[i];
        if (g->x0 < x0) x0 = g->x0;
        if (g->x1 > x1) x1 = g->x1;
        if (g->y0 < y0) y0 = g->y0;
        if (g->y1 > y1) y1 = g->y1;
    }
    const int tx0 = x0 >> GS_TILE_SHIFT, ty0 = y0 >> GS_TILE_SHIFT, tw = (x1 >> GS_TILE_SHIFT) - tx0 + 1, th = (y1 >> GS_TILE_SHIFT) - ty0 + 1;
    const uint32_t nt = (uint32_t)(tw * th), base = k->ntile_off;
    GROW(k, tile_off, ntile_off, ctile_off, base + nt + 1u);
    uint32_t *off = k->tile_off + base;
    memset(off, 0, (size_t)(nt + 1u) * sizeof *off);
    uint32_t *cur = NULL;
    for (int pass = 0; pass < 2; pass++) {
        for (uint32_t i = p0; i < p1; i++) {
            const GPrim *g = &k->prims[i];
            for (int ty = g->y0 >> GS_TILE_SHIFT; ty <= g->y1 >> GS_TILE_SHIFT; ty++) {
                int a, b;
                if (!band_range(k, g, ty, &a, &b)) continue;
                for (int tx = a; tx <= b; tx++) {
                    const uint32_t t = (uint32_t)((ty - ty0) * tw + (tx - tx0));
                    if (!pass) off[t + 1u]++;
                    else k->tile_list[cur[t]++] = i;
                }
            }
        }
        if (!pass) {
            /* counts (tile t's in off[t + 1]) -> starts, absolute in tile_list */
            off[0] = k->ntile_list;
            for (uint32_t t = 1; t <= nt; t++) off[t] += off[t - 1u];
            cur = malloc((size_t)nt * sizeof *cur);
            if (!cur) { k->failed = 1; return -1; }
            memcpy(cur, off, (size_t)nt * sizeof *cur);
            if (off[nt] > k->ctile_list) {
                uint32_t c = k->ctile_list ? k->ctile_list : 4096u;
                while (c < off[nt]) c *= 2u;
                void *q = realloc(k->tile_list, (size_t)c * sizeof *k->tile_list);
                if (!q) { free(cur); k->failed = 1; return -1; }
                k->tile_list = q; k->ctile_list = c;
            }
        }
    }
    free(cur);
    k->ntile_list = off[nt];
    k->ntile_off += nt + 1u;
    GROW(k, steps, nsteps, csteps, k->nsteps + 1u);
    EmGsGpuStep *st = &k->steps[k->nsteps++];
    memset(st, 0, sizeof *st);
    st->gpu = 1; st->s0 = s0; st->s1 = s1; st->p0 = p0; st->p1 = p1;
    st->disp.tile_base = base; st->disp.tiles_w = (uint32_t)tw; st->disp.ox = tx0 * GS_TILE; st->disp.oy = ty0 * GS_TILE;
    st->gw = (uint32_t)tw * GS_TILE; st->gh = (uint32_t)th * GS_TILE;
    k->dispatches++;
    return 0;
}

static int cpu_step(EmGsGpuPack *k, uint32_t s)
{
    if (k->nsteps && !k->steps[k->nsteps - 1u].gpu && k->steps[k->nsteps - 1u].s1 == s) {
        k->steps[k->nsteps - 1u].s1 = s + 1u;
        return 0;
    }
    GROW(k, steps, nsteps, csteps, k->nsteps + 1u);
    EmGsGpuStep *st = &k->steps[k->nsteps++];
    memset(st, 0, sizeof *st);
    st->s0 = s; st->s1 = s + 1u;
    return 0;
}

int em_gs_gpu_pack(EmGsGpuPack *k, const EmGsList *l)
{
    k->nprims = k->nstates = k->nrows = k->ntab = k->nclut = k->ntile_off = k->ntile_list = k->nsteps = 0;
    k->nstq = 0;
    k->fill_ns = 0;
    k->gpu_prims = k->gpu_spans = k->cpu_prims = k->cpu_spans = k->dispatches = 0;
    memset(k->why, 0, sizeof k->why);
    memset(k->tri_mode, 0, sizeof k->tri_mode);
    k->failed = 0;
    GROW(k, tab, ntab, ctab, 1u);
    GROW(k, rows, nrows, crows, 1u);
    GROW(k, clut, nclut, cclut, 256u);
    memset(k->clut, 0, 256u * sizeof *k->clut);
    k->nclut = 256;                    /* (snapshot 0: none) */
    k->nrows = 1; k->ntab = 1;
    memset(&k->rows[0], 0, sizeof k->rows[0]);
    k->tab[0] = 0;
    /* the open dispatch: its target, the pages its spans write and read */
    int open = 0;
    uint32_t dp0 = 0, ds0 = 0, t_fbp = 0, t_fbw = 0, t_zbp = 0;
    int t_z = 0;
    Pm W, R;
    uint64_t clut_serial = 0;
    uint32_t clut_at = 0;
    const uint32_t ns = em_gs_list_spans(l);
    for (uint32_t s = k->first_span; s < ns; s++) {
        const LsSpan *sp = ls_span(l, s);
        if (!sp->n) continue;
        /* the span's route */
        int why = -1, uses_z = 0, pal = 0;
        Pm T, F, Z;
        memset(&T, 0, sizeof T); memset(&F, 0, sizeof F); memset(&Z, 0, sizeof Z);
        const Draw *d0 = &ls_prim(l, sp->first)->d;
        for (uint32_t i = sp->first; i < sp->first + sp->n && why < 0; i++) {
            const struct EmGsPending *p = ls_prim(l, i);
            const Draw *d = &p->d;
            why = why_not(p);
            if (why >= 0) break;
            PgSpan g;
            if (pg_span(d->fpsm, d->fbp, d->fbw, d->sx0, d->sx1, d->sy0, d->sy1, &g)) pm_add(&F, g);
            if (d->zte && (d->ztst >= 2 || !d->zmsk)) {
                uses_z = 1;
                if (pg_span(d->zpsm, d->zbp, d->fbw, d->sx0, d->sx1, d->sy0, d->sy1, &g)) pm_add(&Z, g);
                if (d->zbp != d0->zbp) why = EM_GS_GPU_WHY_ALIAS;
            }
            if (d->fbp != d0->fbp || d->fbw != d0->fbw) why = EM_GS_GPU_WHY_ALIAS;
            if (d->tme) {
                if (p->kind != 6) {    /* (a sprite's texels are taken when it is packed) */
                    const int ux = d->wms >= 2 ? 1023 : (1 << d->tw) - 1, vx = d->wmt >= 2 ? 1023 : (1 << d->th) - 1;
                    if (pg_span(d->tpsm, d->tbp, d->tbw, 0, ux, 0, vx, &g)) pm_add(&T, g);
                }
                if (d->tpsm == EM_GS_PSMT8 || d->tpsm == EM_GS_PSMT4 || d->tpsm == EM_GS_PSMT8H ||
                    d->tpsm == EM_GS_PSMT4HL || d->tpsm == EM_GS_PSMT4HH)
                    pal = 1;
            }
        }
        if (why < 0 && pm_meet(F.m, Z.m)) why = EM_GS_GPU_WHY_ALIAS;
        uint32_t span_p0 = k->nprims, span_rows = k->nrows, span_tab = k->ntab, span_states = k->nstates;
        const uint32_t span_stq = k->nstq;
        if (why < 0) {
            Pm M;
            for (uint32_t i = 0; i < TC_PAGES / 64; i++) M.m[i] = sp->m[i] | F.m[i] | Z.m[i];
            if (!open) {
                open = 1; dp0 = k->nprims; ds0 = s;
                t_fbp = d0->fbp; t_fbw = d0->fbw; t_z = 0; t_zbp = 0;
                memset(&W, 0, sizeof W); memset(&R, 0, sizeof R);
            }
            if (pal && (!clut_serial || clut_serial != sp->clut_serial)) {
                GROW(k, clut, nclut, cclut, k->nclut + 256u);
                const uint16_t *c = l->clut[sp->clut / LS_CCHUNK][sp->clut % LS_CCHUNK];
                for (uint32_t i = 0; i < 256; i++) k->clut[k->nclut + i] = (uint32_t)c[i] | (uint32_t)c[i + 256] << 16;
                clut_at = k->nclut; clut_serial = sp->clut_serial;
                k->nclut += 256u;
            }
            for (uint32_t i = sp->first; i < sp->first + sp->n; i++) {
                struct EmGsPending q = *ls_prim(l, i);
                q.d.c = &q.c;
                if (q.d.zte && q.d.ztst == 0) continue;          /* ZTST NEVER: draws nothing */
                if (k->nprims + 1u > k->cprims) {
                    const uint32_t c = k->cprims ? k->cprims * 2u : 4096u;
                    void *q2 = realloc(k->src, (size_t)c * sizeof *k->src);
                    if (!q2) { k->failed = 1; return -1; }
                    k->src = q2;
                }
                GROW(k, prims, nprims, cprims, k->nprims + 1u);
                k->src[k->nprims] = i;
                GPrim *g = &k->prims[k->nprims];
                memset(g, 0, sizeof *g);
                const int r = q.kind == 6 ? pack_sprite(k, &q.d, &q.v[0], &q.v[1], g)
                                          : pack_triangle(k, &q.d, &q.v[0], &q.v[1], &q.v[2], g);
                if (k->failed) return -1;
                if (r == 0) continue;
                if (q.kind == 6 && q.d.tme) sprite_texels(k, &q.d, g, &T);
                GState st;
                state_of(&q.d, pal ? clut_at : 0u, &st);
                if (!k->nstates || memcmp(&st, &k->states[k->nstates - 1u], sizeof st) != 0) {
                    GROW(k, states, nstates, cstates, k->nstates + 1u);
                    k->states[k->nstates++] = st;
                }
                g->state = k->nstates - 1u;
                if (g->kind == 1u) k->tri_mode[g->tmode]++;
                k->nprims++;
            }
            /* a span that samples pages it writes itself is the CPU model's */
            if (why < 0 && pm_meet(T.m, M.m)) why = EM_GS_GPU_WHY_FEEDBACK;
            if (why < 0) {
                /* a new dispatch where the span's target is another, where it
                 * samples pages the open dispatch wrote, or writes pages it sampled */
                if (dp0 != span_p0 && (t_fbp != d0->fbp || t_fbw != d0->fbw || (uses_z && t_z && t_zbp != d0->zbp) ||
                                       (uses_z && !t_z && pm_meet(Z.m, W.m)) || pm_meet(T.m, W.m) ||
                                       pm_meet(M.m, R.m))) {
                    if (close_dispatch(k, dp0, span_p0, ds0, s) < 0) return -1;
                    dp0 = span_p0; ds0 = s;
                    t_fbp = d0->fbp; t_fbw = d0->fbw; t_z = 0; t_zbp = 0;
                    memset(&W, 0, sizeof W); memset(&R, 0, sizeof R);
                } else if (dp0 == span_p0) {
                    ds0 = s;
                    t_fbp = d0->fbp; t_fbw = d0->fbw; t_z = 0; t_zbp = 0;
                    memset(&W, 0, sizeof W); memset(&R, 0, sizeof R);
                }
                for (uint32_t i = 0; i < TC_PAGES / 64; i++) { W.m[i] |= M.m[i]; R.m[i] |= T.m[i]; }
                if (uses_z) { t_z = 1; t_zbp = d0->zbp; }
                k->gpu_spans++;
                k->gpu_prims += sp->n;
                continue;
            }
            /* (a primitive of the span is not the kernel's: the span goes to the CPU) */
            k->nprims = span_p0; k->nrows = span_rows; k->ntab = span_tab; k->nstq = span_stq;
            if (k->nstates > span_states && span_states) k->nstates = span_states;
        }
        if (open) {
            if (close_dispatch(k, dp0, k->nprims, ds0, s) < 0) return -1;
            open = 0;
        }
        k->why[why]++;
        k->cpu_spans++;
        k->cpu_prims += sp->n;
        if (cpu_step(k, s) < 0) return -1;
    }
    if (open && close_dispatch(k, dp0, k->nprims, ds0, ns) < 0) return -1;
    struct timespec f0, f1;
    clock_gettime(CLOCK_MONOTONIC, &f0);
    pack_fill(k, l);
    clock_gettime(CLOCK_MONOTONIC, &f1);
    k->fill_ns = (double)(f1.tv_sec - f0.tv_sec) * 1e9 + (double)(f1.tv_nsec - f0.tv_nsec);
    return 0;
}

/* em_gs_world.c's span_ends_after_barrier, for a dumped stream. */
static int ends_after_barrier(const EmGs *gs, const EmGsGpuOp *ops, size_t n, size_t i)
{
    for (size_t q = i + 1; q < n && ops[q].op == 0; ++q) {
        const unsigned reg = ops[q].reg;
        if (reg == EM_GS_PRIM || reg == EM_GS_RGBAQ || reg == EM_GS_ST || reg == EM_GS_UV || reg == EM_GS_FOG ||
            reg == EM_GS_XYZF2 || reg == EM_GS_XYZ2 || reg == EM_GS_XYZF3 || reg == EM_GS_XYZ3)
            return 0;
        const int d = em_gs_write_ends_span(gs, reg, ops[q].value);
        if (d)
            return d > 0;
    }
    return 0;
}

int em_gs_gpu_replay_parse(EmGs *gs, const uint8_t *env, size_t env_bytes, const uint8_t *clear, size_t clear_bytes,
                           const EmGsGpuOp *ops, size_t op_count, const uint8_t *gif)
{
    int failed = 0;
    if (env_bytes && em_gs_gif(gs, env, env_bytes) != env_bytes) failed = 1;
    if (clear_bytes && em_gs_gif(gs, clear, clear_bytes) != clear_bytes) failed = 1;
    for (size_t i = 0; i < op_count; ++i) {
        const EmGsGpuOp *o = &ops[i];
        if (o->op == 3) {
            /* em_gs_world.c's barrier_in_span */
            if (gs->pend_n) {
                if (ends_after_barrier(gs, ops, op_count, i))
                    em_gs_flush(gs);
                else
                    em_gs_span_break(gs);
            }
            continue;
        }
        if (failed) continue;
        if (o->op == 0)
            em_gs_write(gs, o->reg, o->value);
        else if (o->op == 2) {
            if (em_gs_gif(gs, gif + o->value, o->reg) != o->reg) failed = 1;
        } else if (em_gs_gif(gs, env, env_bytes) != env_bytes)
            failed = 1;
    }
    em_gs_flush(gs);
    return failed || em_gs_list_failed(gs->list) ? -1 : 0;
}

void em_gs_gpu_cpu_draw(EmGs *gs, const EmGsList *l, uint32_t s0, uint32_t s1, uint32_t prim_end)
{
    for (uint32_t s = s0; s < s1; s++) {
        const LsSpan *sp = ls_span(l, s);
        if (gs->list_clut != sp->clut_serial) {
            memcpy(gs->clut, l->clut[sp->clut / LS_CCHUNK][sp->clut % LS_CCHUNK], sizeof gs->clut);
            gs->list_clut = sp->clut_serial;
            tc_clut_changed(gs);
        }
        gs->dimx = sp->dimx;
        for (uint32_t i = sp->first; i < sp->first + sp->n && i < prim_end; i++) {
            struct EmGsPending q = *ls_prim(l, i);
            draw_one(gs, &q);
        }
    }
}
