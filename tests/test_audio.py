import unittest
import numpy as np
from PySide6.QtMultimedia import QAudioFormat
from psdock.audio import spectrum,decode_pcm
class AudioTests(unittest.TestCase):
 def test_fft_peak_and_amplitude(self):
  rate=48000;n=2048;hz=rate*64/n;x=.5*np.sin(2*np.pi*hz*np.arange(n)/rate);f,level=spectrum(x,rate)
  self.assertEqual(f[np.argmax(level)],hz);self.assertAlmostEqual(float(max(level)),-6.02,places=1)
 def test_stereo_channel_selection(self):
  fmt=QAudioFormat();fmt.setSampleRate(48000);fmt.setChannelCount(2);fmt.setSampleFormat(QAudioFormat.Int16)
  raw=np.array([[32767,-32768],[0,16384]],dtype='<i2').tobytes();x=decode_pcm(raw,fmt,1);np.testing.assert_allclose(x,[-1,.5])
 def test_short_or_nonfinite(self):
  self.assertIsNone(spectrum([1,2],48000));fmt=QAudioFormat();fmt.setSampleRate(48000);fmt.setChannelCount(1);fmt.setSampleFormat(QAudioFormat.Float)
  self.assertTrue(np.isfinite(decode_pcm(np.array([float('nan'),float('inf')],dtype='<f4').tobytes(),fmt)).all())
