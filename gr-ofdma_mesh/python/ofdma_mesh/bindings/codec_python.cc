/*
 * Hand-written pybind11 bindings for the codec helpers (ldpc.h, tb.h, qam.h, mcs.h).
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

/* BINDTOOL_GEN_AUTOMATIC(0)                                                       */
/* BINDTOOL_USE_PYGCCXML(0)                                                        */
/* BINDTOOL_HEADER_FILE(ldpc.h)                                                    */
/* BINDTOOL_HEADER_FILE_HASH(0)                                                    */

#include <pybind11/complex.h>
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <gnuradio/ofdma_mesh/ldpc.h>
#include <gnuradio/ofdma_mesh/mcs.h>
#include <gnuradio/ofdma_mesh/qam.h>
#include <gnuradio/ofdma_mesh/tb.h>

namespace py = pybind11;
using namespace gr::ofdma_mesh;

using u8arr = py::array_t<uint8_t, py::array::c_style | py::array::forcecast>;
using f32arr = py::array_t<float, py::array::c_style | py::array::forcecast>;
using c64arr = py::array_t<std::complex<float>, py::array::c_style | py::array::forcecast>;

namespace {

std::vector<uint8_t> to_vec(const u8arr& a)
{
    auto b = a.request();
    const uint8_t* p = static_cast<const uint8_t*>(b.ptr);
    return std::vector<uint8_t>(p, p + b.size);
}

u8arr to_arr(const std::vector<uint8_t>& v)
{
    u8arr out(v.size());
    std::copy(v.begin(), v.end(), out.mutable_data());
    return out;
}

} // namespace

void bind_codec(py::module& m)
{
    m.def("nr_lifting_set", &nr_lifting_set, py::arg("zc"));
    m.def("nr_min_lifting", &nr_min_lifting, py::arg("kb"), py::arg("kprime"));

    py::class_<nr_ldpc_code, std::shared_ptr<nr_ldpc_code>>(m, "nr_ldpc_code")
        .def(py::init<int, int>(), py::arg("bg"), py::arg("zc"))
        .def("bg", &nr_ldpc_code::bg)
        .def("zc", &nr_ldpc_code::zc)
        .def("K", &nr_ldpc_code::K)
        .def("N", &nr_ldpc_code::N)
        .def("n_full", &nr_ldpc_code::n_full)
        .def("n_rows", &nr_ldpc_code::n_rows)
        .def("n_cols", &nr_ldpc_code::n_cols)
        .def(
            "encode",
            [](const nr_ldpc_code& c, const u8arr& info) {
                if (info.size() != c.K())
                    throw std::invalid_argument("encode: info must have K bits");
                u8arr out(c.n_full());
                c.encode(info.data(), out.mutable_data());
                return out;
            },
            py::arg("info"))
        .def(
            "check",
            [](const nr_ldpc_code& c, const u8arr& cw) {
                if (cw.size() != c.n_full())
                    throw std::invalid_argument("check: codeword must have n_full bits");
                return c.check(cw.data());
            },
            py::arg("cw"))
        .def(
            "decode",
            [](const nr_ldpc_code& c,
               const f32arr& llr,
               int max_iter,
               int active_cols,
               float alpha) {
                if (llr.size() != c.n_full())
                    throw std::invalid_argument("decode: llr must have n_full values");
                u8arr out(c.K());
                int it;
                {
                    py::gil_scoped_release release;
                    it = c.decode(llr.data(), out.mutable_data(), max_iter, active_cols, alpha);
                }
                return py::make_tuple(it, out);
            },
            py::arg("llr"),
            py::arg("max_iter") = 20,
            py::arg("active_cols") = -1,
            py::arg("alpha") = 0.75f);

    m.def(
        "nr_crc24a",
        [](const u8arr& b) { return nr_crc24a(b.data(), (int)b.size()); },
        py::arg("bits"));
    m.def(
        "nr_crc24b",
        [](const u8arr& b) { return nr_crc24b(b.data(), (int)b.size()); },
        py::arg("bits"));
    m.def(
        "nr_crc16", [](const u8arr& b) { return nr_crc16(b.data(), (int)b.size()); }, py::arg("bits"));
    m.def(
        "nr_gold_sequence",
        [](uint32_t c_init, int len) {
            u8arr out(len);
            nr_gold_sequence(c_init, len, out.mutable_data());
            return out;
        },
        py::arg("c_init"),
        py::arg("length"));

    py::class_<tb_params>(m, "tb_params")
        .def(py::init<>())
        .def_readonly("A", &tb_params::A)
        .def_readonly("L", &tb_params::L)
        .def_readonly("bg", &tb_params::bg)
        .def_readonly("C", &tb_params::C)
        .def_readonly("Lcb", &tb_params::Lcb)
        .def_readonly("Kprime", &tb_params::Kprime)
        .def_readonly("Zc", &tb_params::Zc)
        .def_readonly("K", &tb_params::K)
        .def_readonly("F", &tb_params::F)
        .def_readonly("N", &tb_params::N)
        .def_readonly("G", &tb_params::G)
        .def_readonly("Qm", &tb_params::Qm)
        .def_readonly("rv", &tb_params::rv)
        .def_readonly("E", &tb_params::E)
        .def_readonly("valid", &tb_params::valid)
        .def("__repr__", [](const tb_params& p) {
            return "<tb_params A=" + std::to_string(p.A) + " G=" + std::to_string(p.G) +
                   " Qm=" + std::to_string(p.Qm) + " bg=" + std::to_string(p.bg) +
                   " C=" + std::to_string(p.C) + " Zc=" + std::to_string(p.Zc) +
                   " valid=" + std::to_string(p.valid) + ">";
        });
    m.def("nr_tb_params",
          &nr_tb_params,
          py::arg("A"),
          py::arg("R"),
          py::arg("G"),
          py::arg("Qm"),
          py::arg("rv") = 0);
    m.def(
        "nr_tb_encode",
        [](const u8arr& payload, const tb_params& p, uint32_t c_init) {
            auto v = to_vec(payload);
            std::vector<uint8_t> out;
            {
                py::gil_scoped_release release;
                out = nr_tb_encode(v, p, c_init);
            }
            return to_arr(out);
        },
        py::arg("payload_bits"),
        py::arg("params"),
        py::arg("c_init"));
    m.def(
        "nr_tb_decode",
        [](const f32arr& llr, const tb_params& p, uint32_t c_init, int max_iter) {
            if ((int)llr.size() != p.G)
                throw std::invalid_argument("nr_tb_decode: llr must have G values");
            std::vector<uint8_t> out;
            int iters = 0;
            bool ok;
            {
                py::gil_scoped_release release;
                ok = nr_tb_decode(llr.data(), p, c_init, max_iter, out, &iters);
            }
            return py::make_tuple(ok, to_arr(out), iters);
        },
        py::arg("llr"),
        py::arg("params"),
        py::arg("c_init"),
        py::arg("max_iter") = 20);
    m.def(
        "bytes_to_bits",
        [](py::bytes b) {
            std::string s = b;
            return to_arr(bytes_to_bits(std::vector<uint8_t>(s.begin(), s.end())));
        },
        py::arg("data"));
    m.def(
        "bits_to_bytes",
        [](const u8arr& bits) {
            auto v = bits_to_bytes(to_vec(bits));
            return py::bytes(reinterpret_cast<const char*>(v.data()), v.size());
        },
        py::arg("bits"));

    m.def(
        "nr_qam_map",
        [](const u8arr& bits, int qm) {
            if (bits.size() % qm)
                throw std::invalid_argument("nr_qam_map: bit count must be a multiple of qm");
            const int n = (int)(bits.size() / qm);
            c64arr out(n);
            nr_qam_map(bits.data(), n, qm, out.mutable_data());
            return out;
        },
        py::arg("bits"),
        py::arg("qm"));
    m.def(
        "nr_qam_llr",
        [](const c64arr& y, const f32arr& snr, int qm) {
            if (snr.size() != y.size())
                throw std::invalid_argument("nr_qam_llr: snr must match y");
            f32arr out(y.size() * qm);
            nr_qam_llr(y.data(), snr.data(), (int)y.size(), qm, out.mutable_data());
            return out;
        },
        py::arg("y"),
        py::arg("snr"),
        py::arg("qm"));

    py::class_<mcs_info>(m, "mcs_info")
        .def_readonly("index", &mcs_info::index)
        .def_readonly("qm", &mcs_info::qm)
        .def_readonly("r1024", &mcs_info::r1024)
        .def_readonly("se", &mcs_info::se)
        .def("__repr__", [](const mcs_info& mi) {
            return "<mcs " + std::to_string(mi.index) + " qm=" + std::to_string(mi.qm) +
                   " r1024=" + std::to_string(mi.r1024) + ">";
        });
    m.def("nr_mcs_count", &nr_mcs_count);
    m.def("nr_mcs", &nr_mcs, py::arg("index"));
    m.def("nr_tbs", &nr_tbs, py::arg("n_re"), py::arg("qm"), py::arg("r"));
    m.def("nr_tbs_mcs", &nr_tbs_mcs, py::arg("n_re"), py::arg("mcs_index"));
}
