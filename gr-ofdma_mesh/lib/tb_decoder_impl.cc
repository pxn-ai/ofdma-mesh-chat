/* -*- c++ -*- */
/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include <gnuradio/io_signature.h>
#include <gnuradio/ofdma_mesh/frame.h>
#include <gnuradio/ofdma_mesh/mcs.h>
#include <gnuradio/ofdma_mesh/tb.h>
#include <gnuradio/ofdma_mesh/tb_decoder.h>
#include <atomic>

namespace gr {
namespace ofdma_mesh {

class tb_decoder_impl : public tb_decoder
{
private:
    const int d_max_iter;
    std::atomic<uint64_t> d_ok{ 0 };
    std::atomic<uint64_t> d_fail{ 0 };
    std::vector<tb_params> d_params; // per MCS, for N_DATA_RE

    void handle(const pmt::pmt_t& msg)
    {
        if (!pmt::is_pair(msg) || !pmt::is_dict(pmt::car(msg)) || !pmt::is_f32vector(pmt::cdr(msg)))
            return;
        pmt::pmt_t meta = pmt::car(msg);
        const int mcs = (int)pmt::to_long(pmt::dict_ref(meta, pmt::mp("mcs"), pmt::from_long(-1)));
        const long c_init = pmt::to_long(pmt::dict_ref(meta, pmt::mp("c_init"), pmt::from_long(0)));
        if (mcs < 0 || mcs >= (int)d_params.size())
            return;
        const tb_params& p = d_params[mcs];
        size_t n = 0;
        const float* llr = pmt::f32vector_elements(pmt::cdr(msg), n);
        if ((int)n != p.G)
            return;
        std::vector<uint8_t> bits;
        int iterations = 0;
        const bool ok = nr_tb_decode(llr, p, (uint32_t)c_init, d_max_iter, bits, &iterations);
        meta = pmt::dict_add(meta, pmt::mp("iterations"), pmt::from_long(iterations));
        if (ok) {
            d_ok++;
            const auto bytes = bits_to_bytes(bits);
            message_port_pub(pmt::mp("pdu"),
                             pmt::cons(meta, pmt::init_u8vector(bytes.size(), bytes.data())));
        } else {
            d_fail++;
            message_port_pub(pmt::mp("fail"), meta);
        }
    }

public:
    explicit tb_decoder_impl(int max_iterations)
        : gr::block("tb_decoder", gr::io_signature::make(0, 0, 0), gr::io_signature::make(0, 0, 0)),
          d_max_iter(max_iterations)
    {
        for (int m = 0; m < nr_mcs_count(); m++) {
            const auto mi = nr_mcs(m);
            const int tbs = nr_tbs_mcs(frame::N_DATA_RE, m);
            d_params.push_back(
                nr_tb_params(tbs, mi.r1024 / 1024.0, frame::N_DATA_RE * mi.qm, mi.qm, 0));
        }
        message_port_register_in(pmt::mp("job"));
        set_msg_handler(pmt::mp("job"), [this](const pmt::pmt_t& m) { handle(m); });
        message_port_register_out(pmt::mp("pdu"));
        message_port_register_out(pmt::mp("fail"));
    }

    uint64_t decoded() const override { return d_ok; }
    uint64_t failed() const override { return d_fail; }
};

tb_decoder::sptr tb_decoder::make(int max_iterations)
{
    return gnuradio::make_block_sptr<tb_decoder_impl>(max_iterations);
}

} // namespace ofdma_mesh
} // namespace gr
