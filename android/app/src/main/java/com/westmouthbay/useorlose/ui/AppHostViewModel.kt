package com.westmouthbay.useorlose.ui

import androidx.lifecycle.ViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Activity-scoped app host state that survives recomposition and rotation
 * but never persists: currently the one-time Restore defaults
 * acknowledgment (SC3). A cold start always begins with the flag cleared.
 */
class AppHostViewModel : ViewModel() {

    private val _showRestoreDefaultsAcknowledgment = MutableStateFlow(false)
    val showRestoreDefaultsAcknowledgment: StateFlow<Boolean> =
        _showRestoreDefaultsAcknowledgment.asStateFlow()

    fun showRestoreDefaultsAcknowledgment() {
        _showRestoreDefaultsAcknowledgment.value = true
    }

    fun dismissRestoreDefaultsAcknowledgment() {
        _showRestoreDefaultsAcknowledgment.value = false
    }
}
