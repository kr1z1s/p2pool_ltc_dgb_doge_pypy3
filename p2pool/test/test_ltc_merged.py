import json
import os
import time
import unittest

from p2pool import data as p2pool_data, ltc_merged
from p2pool.bitcoin import data as bitcoin_data, script
from p2pool.util import pack

GOLDEN_DIR = os.environ.get('P2POOL_GOLDEN_DIR', os.path.join(os.path.dirname(__file__), 'golden'))
NET = __import__('p2pool.networks.litecoin_v36', fromlist=['dummy'])


class LtcMergedTests(unittest.TestCase):
    def test_decay_and_shared_helpers(self):
        self.assertEqual(ltc_merged.decay_per(4320), 1098805958160)
        self.assertEqual(len(ltc_merged.GENTX_BEFORE_REFHASH), 35)
        self.assertEqual(ltc_merged.GENTX_BEFORE_REFHASH.hex(),
                         '17a9148c6272621d89e8fa526dd86acff60c7136be8e8587'
                         '00000000000000002a6a28')
        self.assertEqual(ltc_merged.merged_height_push(100).hex(), '0164')
        self.assertEqual(ltc_merged.canonical_merged_script_sig(100),
                         b'\x01\x64/P2Pool v36/')

    def test_golden_gentx_vectors(self):
        if not os.path.isdir(GOLDEN_DIR):
            self.skipTest('golden fixtures not present')
        for name in ('empty_difftest_p2wpkh', 'empty_difftest_p2pkh',
                     'twotx_difftest_p2wpkh', 'threetx_difftest_p2pkh'):
            c = json.load(open(os.path.join(
                GOLDEN_DIR, 'ltc_gentx_%s.json' % name)))
            fix = c['artifact']
            sdf = fix['share_info']['share_data']
            txs = []
            tx_map = {}
            for rh, fee in zip(c['gbt_transactions'], c['gbt_transaction_fees']):
                raw = bytes.fromhex(rh)
                h = bitcoin_data.hash256(raw)
                hx = '%064x' % h
                tx = dict(data=rh, txid=hx, hash=hx, fee=fee, weight=len(raw) * 4)
                txs.append(tx)
                tx_map[bitcoin_data.hex_to_hash(hx)] = tx
            sd = dict(previous_share_hash=None,
                      coinbase=bytes.fromhex(sdf['coinbase']['__hex__']),
                      nonce=sdf['nonce'], pubkey_hash=sdf['pubkey_hash'],
                      pubkey_type=sdf['pubkey_type'], subsidy=sdf['subsidy'],
                      donation=sdf['donation'], stale_info=None,
                      desired_version=36)
            hashes = [bitcoin_data.hex_to_hash(h)
                      for h in c['gbt_transaction_hashes']]
            tracker = p2pool_data.OkayTracker(NET)
            si, gentx, other, get_share = ltc_merged.LtcMergedShare36.generate_transaction(
                tracker, sd, int(c['block_target_hex'], 16), int(c['frozen_epoch']),
                2**256 - 1, dict(branch=[], index=0),
                list(zip(hashes, c['gbt_transaction_fees'])), NET,
                known_txs=tx_map, base_subsidy=c['subsidy'])
            self.assertEqual(bitcoin_data.tx_type.pack(gentx).hex(),
                             fix['gentx_hex'])
            self.assertEqual(other, hashes)
            si_type = ltc_merged.LtcMergedShare36.get_dynamic_types(NET)['share_info_type']
            self.assertEqual(si_type.pack(si).hex(),
                             fix['share_info_packed_hex'])

    def test_aux_commitment_multi(self):
        base = dict(
            version=0x620004, previous_block=1, merkle_root=2,
            timestamp=1700000000, bits=bitcoin_data.FloatingInteger(0x1a009aa3),
            nonce=0)
        doge = dict(
            chain_id=98, block_hash=bitcoin_data.hash256(
                bitcoin_data.block_header_type.pack(base)),
            target=10**9, info=dict(chain_id=98))
        other_hdr = dict(base, version=0x320004)  # chain id 50 in nVersion>>16
        other = dict(
            chain_id=50,
            block_hash=bitcoin_data.hash256(
                bitcoin_data.block_header_type.pack(other_hdr)),
            target=10**9, info=dict(chain_id=50))
        entries = [doge, other]
        mm = ltc_merged.build_aux_commitment(entries)
        self.assertEqual(len(mm), 44)
        self.assertEqual(mm[:4], b'\xfa\xbemm')
        root = pack.IntType(256, 'big').unpack(mm[4:36])
        size = pack.IntType(32).unpack(mm[36:40])
        self.assertGreaterEqual(size, 2)
        self.assertNotEqual(doge['aux_index'], other['aux_index'])
        why = ltc_merged.check_merged_aux_commitment(
            [(e['chain_id'], bitcoin_data.block_header_type.pack(
                base if e['chain_id'] == 98 else other_hdr)) for e in entries],
            root, size)
        self.assertEqual(why, '')
        bad = ltc_merged.check_merged_aux_commitment(
            [(98, bitcoin_data.block_header_type.pack(dict(base, nonce=1))),
             (50, bitcoin_data.block_header_type.pack(other_hdr))],
            root, size)
        self.assertIn('aux root', bad)

    def test_doge_block_builder(self):
        tpl = dict(version=0x620004, height=100,
                   coinbasevalue=1000000000, previousblockhash='%064x' % 123,
                   curtime=1700000000, bits='1a009aa3',
                   target='0000000000000071e667' + '0' * 52,
                   auxpow=dict(chainid=98, target='0000000000000071e667' + '0' * 52),
                   transactions=[])
        tracker = p2pool_data.OkayTracker(NET)
        b = ltc_merged.build_merged_block_from_template(tpl, tracker, None)
        self.assertEqual(b['info']['chain_id'], 98)
        self.assertEqual(b['header']['version'] >> 16, 98)
        self.assertEqual(len(b['info']['block_header']), 80)


    def test_coinbase_may_hold_unmarked_short_coinbase(self):
        # A node without merged work (or one where merged block building
        # failed) has a short coinbase scriptSig: height push + /P2Pool/.
        # It must not raise IndexError and must not look like an unmarked
        # 40-byte merged commitment.
        for short in (b'', b'\x00', b'\x01\x00\x00\x00',
                      b'\x01\x64/P2Pool/', b'\x01\x00\x00\x00/P2Pool/',
                      b'x' * 39):
            self.assertFalse(ltc_merged._coinbase_may_hold_unmarked(short),
                             'short coinbase len=%d' % len(short))
        # Exactly 40 bytes with a power-of-two size at offset 32 is the
        # shape of a merged commitment.
        valid = b'\x00' * 32 + (1).to_bytes(4, 'little') + b'\x00' * 4
        self.assertTrue(ltc_merged._coinbase_may_hold_unmarked(valid))
        # Direct caller path: V36 share with no merged_coinbase_info and a
        # short coinbase must validate without IndexError.
        class _Share:
            VERSION = ltc_merged.VERSION_V3601
        sh = _Share()
        sh.share_info = {'merged_coinbase_info': []}
        sh.share_data = {'coinbase': b'\x01\x64/P2Pool/'}
        self.assertIsNone(ltc_merged.verify_merged_coinbase_commitment(sh, None, None))


    def test_v36_weights_use_constant_chain_length_decay(self):
        from types import SimpleNamespace

        class Sh:
            target = int(bitcoin_data.difficulty_to_target(1.0))
            share_data = {'donation': 0}
            new_script = b'\x51'

        class Tracker:
            net = SimpleNamespace(CHAIN_LENGTH=8640)

            def get_chain(self, prev_hash, n):
                return [Sh(), Sh()]

        ltc_merged._WEIGHTS_CACHE.clear()
        w_short = ltc_merged.get_v36_decayed_weights(Tracker(), 'prev-a', 2)[0]
        w_full = ltc_merged.get_v36_decayed_weights(Tracker(), 'prev-b', 8640)[0]
        self.assertEqual(w_short, w_full)
        # The decay step itself must be derived from net.CHAIN_LENGTH.
        self.assertEqual(ltc_merged.decay_per(8640), 1099158792968)


    def test_v3601_single_aux_root_check_on_short_chain(self):
        from types import SimpleNamespace

        class Net:
            REAL_CHAIN_LENGTH = 8640
            CHAIN_LENGTH = 8640

        class Tracker:
            items = {}
            net = Net()

            def get_height(self, h):
                return 0

        hdr = bytearray(80)
        hdr[0:4] = (0x620004).to_bytes(4, 'little')
        root = bitcoin_data.hash256(bytes(hdr))

        def make_share(version, root_val, header_bytes=None):
            hb = bytes(hdr) if header_bytes is None else header_bytes
            cb = (b'\x01\x64/P2Pool v36/' + b'\xfa\xbe\x6d\x6d'
                  + pack.IntType(256, 'big').pack(root_val)
                  + pack.IntType(32).pack(1) + pack.IntType(32).pack(0))
            return SimpleNamespace(
                VERSION=version,
                share_info={'merged_coinbase_info': [{'chain_id': 98, 'block_header': hb}]},
                share_data={'coinbase': cb, 'previous_share_hash': None})

        # Valid single-chain root passes even without chain history.
        self.assertIsNone(ltc_merged.verify_merged_coinbase_commitment(
            make_share(3601, root), Tracker(), Net()))
        # Wrong root must not be skipped just because prev/height is absent.
        with self.assertRaisesRegex(ValueError, 'aux_merkle_root'):
            ltc_merged.verify_merged_coinbase_commitment(
                make_share(3601, 0), Tracker(), Net())
        # Short header must not be skipped by the single-chain fast path.
        with self.assertRaisesRegex(ValueError, 'header too short'):
            ltc_merged.verify_merged_coinbase_commitment(
                make_share(3601, root, bytes(hdr)[:79]), Tracker(), Net())

    def test_v36_short_chain_does_not_parse_mm_before_depth_check(self):
        from types import SimpleNamespace

        class Net:
            REAL_CHAIN_LENGTH = 8640
            CHAIN_LENGTH = 8640

        class Tracker:
            items = {}
            net = Net()

            def get_height(self, h):
                return 0

        hdr = bytearray(80)
        hdr[0:4] = (0x620004).to_bytes(4, 'little')
        info = [{'chain_id': 98, 'block_header': bytes(hdr)}]
        # V36 on a short/missing chain: c2pool returns before parsing mm_data.
        sh36 = SimpleNamespace(
            VERSION=36, share_info={'merged_coinbase_info': info},
            share_data={'coinbase': b'\x01\x64/P2Pool/', 'previous_share_hash': 123})
        self.assertIsNone(ltc_merged.verify_merged_coinbase_commitment(
            sh36, Tracker(), Net()))
        # V3601 enforces the aux commitment at any depth, marker required.
        sh3601 = SimpleNamespace(
            VERSION=3601, share_info={'merged_coinbase_info': info},
            share_data={'coinbase': b'\x01\x64/P2Pool/', 'previous_share_hash': 123})
        with self.assertRaisesRegex(ValueError, 'no mm_data marker'):
            ltc_merged.verify_merged_coinbase_commitment(sh3601, Tracker(), Net())


if __name__ == '__main__':
    unittest.main()
